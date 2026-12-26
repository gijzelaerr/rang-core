# SPDX-License-Identifier: MIT
"""Spectral-line steps on a Measurement Set (research/spectral-line-scope.md,
gate note research/l1-line-gate.md).

`snel line subtract` is step L5 (#202): CORRECTED_DATA -= MODEL_DATA,
as CARACal 1.2.2's line worker runs it by default (`subtractmodelcol`,
msutils `sumcols`), and `--add` puts the model back. The data column carries
a keyword, `SNEL_MODEL_SUBTRACTED`, that records the model column, the
direction in progress and how many rows are done, so that

- a second subtraction is refused (the guard CARACal keeps in its own
  state, here kept in the MS itself, where every tool reading it sees it);
- an interrupted run resumes from the last row written: each chunk's
  original values are saved beside the MS (`<ms>.flagversions/`) before it
  is written and dropped once the row count has moved on, and a resume puts
  them back first, so no chunk is done twice;
- `--add` is refused when no subtraction is recorded.

The arithmetic is NumPy's complex64 subtraction (and addition) on the
columns as stored, so the result is bit-identical to NumPy on the same
columns (gate L-0, L5). Adding back restores the original bits only where
the float32 subtraction was exact; it is not a bitwise undo.
"""

import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np

from . import core_ms, legacy, line_fit
from . import core_writeback as wb
from .formats import flagversions

KEYWORD = "SNEL_MODEL_SUBTRACTED"
CONTSUB_KEYWORD = "SNEL_UV_CONTSUB"


class LineError(Exception):
    """A line step refused to run: the message says why and what to do."""


def _has_weight_spectrum(ms, table, ref_column):
    from . import core_pipeline

    if "WEIGHT_SPECTRUM" not in table.colnames() or not table.nrows:
        return False
    cell = tuple(table.getcol(ref_column, 0, 1).shape[1:])
    ddid = np.asarray(table.getcol("DATA_DESC_ID"))
    try:
        return core_pipeline._weight_spectrum_state(ms, table, ddid, cell)
    except core_pipeline.Refused as exc:
        raise LineError(str(exc)) from None


def _state(w, column, keyword):
    keywords = w.layout["descriptions"].get(column, {}).get("keywords", {})
    return _recorded(keywords, keyword)


def _recorded(keywords, keyword):
    """The state in `keywords` under `keyword`, or under its name of before
    the project's rename (`snel.legacy`)."""
    for name in legacy.keyword_names(keyword):
        value = keywords.get(name)
        if isinstance(value, dict):
            return dict(value)
    return None


def _put_state(w, column, keyword, state):
    w.table.putcolkeyword(column, keyword, state)
    keywords = (
        w.layout["descriptions"].setdefault(column, {}).setdefault("keywords", {})
    )
    keywords[keyword] = dict(state)
    for old in legacy.keyword_names(keyword)[1:]:
        if keywords.pop(old, None) is not None:
            w.table.removecolkeyword(column, old)
    w.table.flush()


def _clear_state(w, column, keyword):
    keywords = w.layout["descriptions"].get(column, {}).get("keywords", {})
    for name in legacy.keyword_names(keyword):
        if keywords.pop(name, None) is not None:
            w.table.removecolkeyword(column, name)
    w.table.flush()


def _pending_path(ms, column):
    top, name = flagversions.root(ms), f"line-{column.lower()}-pending.npz"
    return legacy.existing(top / f"snel-{name}", top / f"rang-{name}")


def _save_pending(path, start, values):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as fh:
        np.savez(fh, start=np.int64(start), **values)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def _write_columns(w, start, values):
    for name, value in values.items():
        w.write(name, start, value)


def _rewrite(w, ms, column, keyword, state, start_row, resuming, step, say, on_chunk):
    """Rewrite every row from `start_row` on, chunk by chunk: `step(lo, m)`
    returns ({column: values} to write, the originals of those columns).
    The originals are saved beside the MS before each write and dropped
    once `keyword`'s `rows_done` has moved on: a run killed in between puts
    them back when it resumes, so no chunk is ever done twice."""
    fields = w.read("FIELD_ID", 0, w.nrows)
    w.start_column(column, fields, in_place=True, resuming=resuming)
    pending = _pending_path(ms, column)
    if resuming and pending.is_file():
        # Read whole and closed: Windows cannot unlink an open file.
        with np.load(pending) as saved:
            lo = int(saved["start"])
            back = {k: saved[k] for k in saved.files if k != "start"}
        rows = len(next(iter(back.values())))
        if lo == start_row:
            _write_columns(w, lo, back)
            say(f"rows {lo}+{rows} put back as they were before the stop")
        elif lo + rows != start_row:
            raise LineError(
                f"{pending} holds rows {lo}+{rows}, the keyword says {start_row} "
                f"rows are done; regenerate {column} (snel apply) and start "
                "again"
            )
        pending.unlink()
    elif pending.is_file():
        pending.unlink()
    _put_state(w, column, keyword, {**state, "rows_done": int(start_row)})
    for start, n in w.chunks():
        if start + n <= start_row:
            continue
        lo = max(start, start_row)
        m = n - (lo - start)
        values, originals = step(lo, m)
        _save_pending(pending, lo, originals)
        _write_columns(w, lo, values)
        _put_state(w, column, keyword, {**state, "rows_done": int(lo + m)})
        pending.unlink()
        if on_chunk is not None:
            on_chunk(lo, m)
    w.finish_column(column)


def subtract_model(
    ms,
    column="CORRECTED_DATA",
    model="MODEL_DATA",
    add=False,
    chunk_rows=None,
    log=None,
    on_chunk=None,
    meta=None,
):
    """`column` -= `model` over every row (`add`: `column` += `model`, which
    undoes a recorded subtraction). Returns {"direction", "rows",
    "resumed_from"}. CORRECTED_DATA is added as a copy of DATA when missing,
    as CASA's clearcal would. Raises `LineError` for a second subtraction,
    an add with nothing recorded, a model column that is missing, or a
    recorded model column that differs from `model`."""
    direction = "add" if add else "subtract"

    def say(text):
        if log is not None:
            log(f"line {direction}: {text}")

    if column == "DATA":
        raise LineError(
            "line subtract never writes DATA (write-back keeps the observed "
            "visibilities); subtract from CORRECTED_DATA"
        )
    with wb.WriteBack(ms, stage=f"line-{direction}", chunk_rows=chunk_rows) as w:
        if model not in w.colnames():
            raise LineError(
                f"{ms} has no {model} column: predict the continuum model first "
                "(snel selfcal, or gemclean -predict)"
            )
        if column == "CORRECTED_DATA":
            w.ensure_column(column)
        elif column not in w.colnames():
            raise LineError(f"{ms} has no {column} column")
        state = _state(w, column, KEYWORD)
        start_row = 0
        if state is not None and state.get("model") != model:
            raise LineError(
                f"{column} records a {state.get('state')} of {state.get('model')}, "
                f"not {model}; add that model back first"
            )
        if state is None:
            if add:
                raise LineError(
                    f"{column} records no model subtraction; nothing to add back"
                )
        elif state.get("state") == "subtracted":
            if not add:
                raise LineError(
                    f"{column} already has {model} subtracted (keyword {KEYWORD}); "
                    "a second subtraction is refused. Add it back first with "
                    "snel line subtract --add"
                )
        elif state.get("state") == direction + "ing":
            start_row = int(state.get("rows_done", 0))
            say(f"resuming at row {start_row}")
        else:
            other = "subtract" if add else "add"
            raise LineError(
                f"an interrupted {other} of {model} on {column} stopped at row "
                f"{state.get('rows_done')}; finish it first (snel line "
                f"subtract{' --add' if other == 'add' else ''})"
            )
        w.require_complete([model])
        nrows = w.nrows
        arith = np.add if add else np.subtract

        def step(lo, m):
            data = w.read(column, lo, m)
            values = arith(data, w.read(model, lo, m).astype(data.dtype, copy=False))
            return {column: values}, {column: data}

        resuming = state is not None and state.get("state") == direction + "ing"
        base = {**(meta or {}), "model": model}
        _rewrite(
            w,
            ms,
            column,
            KEYWORD,
            {**base, "state": direction + "ing"},
            start_row,
            resuming,
            step,
            say,
            on_chunk,
        )
        if add:
            _clear_state(w, column, KEYWORD)
        else:
            _put_state(
                w,
                column,
                KEYWORD,
                {**base, "state": "subtracted", "rows_done": int(nrows)},
            )
    say(f"{model} {'added to' if add else 'subtracted from'} {column} on {nrows} rows")
    return {"direction": direction, "rows": int(nrows), "resumed_from": start_row}


def spectral_window(ms):
    """(spw id, CHAN_FREQ in Hz, MEAS_FREQ_REF) of the one spectral window
    the rows of `ms` use; `LineError` when they use more than one."""
    with core_ms.open_table(ms) as t:
        ddids = set()
        for start, n in flagversions.spans(t.nrows, 1 << 20):
            ddids.update(np.unique(t.getcol("DATA_DESC_ID", start, n)).tolist())
    with core_ms.open_table(Path(ms) / "DATA_DESCRIPTION") as dd:
        spw_of = dd.getcol("SPECTRAL_WINDOW_ID")
    spws = sorted({int(spw_of[d]) for d in ddids})
    if len(spws) != 1:
        raise LineError(
            f"{ms} has rows in spectral windows {spws}; the line steps take one. "
            "Split one out first (CASA split or mstransform spw=...)"
        )
    with core_ms.open_table(Path(ms) / "SPECTRAL_WINDOW") as sw:
        freq = np.asarray(sw.getcol("CHAN_FREQ", spws[0], 1)[0], float)
        ref = int(sw.getcol("MEAS_FREQ_REF", spws[0], 1)[0])
    return spws[0], freq, ref


def uv_contsub(
    ms,
    fitspw=None,
    exclude=None,
    order=1,
    column="CORRECTED_DATA",
    chunk_rows=None,
    log=None,
    on_chunk=None,
    flag_backup=None,
):
    """Step L7 (#206): subtract from `column`, per row (integration and
    baseline) and correlation, a polynomial continuum of `order` fitted by
    weighted least squares to the real and imaginary parts over the
    unflagged line-free channels: `fitspw` selects them, `exclude` takes
    channels out (both CASA-style selections, `snel.line_fit
    .channel_selection`; neither: every channel, CARACal's default).
    Weights are WEIGHT_SPECTRUM when the MS has it, else WEIGHT. A row and
    correlation with fewer than `order + 1` usable channels is flagged on
    every channel and left as it was. Written in place, guarded as `line
    subtract` is (keyword `SNEL_UV_CONTSUB`): a second fit is refused and an
    interrupted one resumes. Run it on the topocentric channels before the
    regrid (`line regrid`), as CARACal's mstransform does."""

    def say(text):
        if log is not None:
            log(f"line uvcontsub: {text}")

    if column == "DATA":
        raise LineError("line uvcontsub never writes DATA; use CORRECTED_DATA")
    if int(order) < 0:
        raise LineError(f"fit order {order}: give 0 or more")
    order = int(order)
    _, freq, _ = spectral_window(ms)
    try:
        fit = line_fit.channel_selection(fitspw, freq)
        if exclude:
            fit &= ~line_fit.channel_selection(exclude, freq)
    except ValueError as exc:
        raise LineError(str(exc)) from None
    if int(fit.sum()) < order + 1:
        raise LineError(
            f"{int(fit.sum())} line-free channels selected; a fit of order {order} "
            f"needs at least {order + 1}"
        )
    record = {
        "order": order,
        "fitspw": str(fitspw or ""),
        "exclude": str(exclude or ""),
    }
    # A uvcontsub that stopped left FLAG part-written: this step's own
    # resume puts the stopped chunk back, so write-back may continue.
    prior = wb.read_journal(ms) or {}
    again = "continue" if prior.get("stage") == "line-uvcontsub" else "refuse"
    with wb.WriteBack(
        ms,
        stage="line-uvcontsub",
        chunk_rows=chunk_rows,
        on_interrupted=again,
        **({"flag_backup": flag_backup} if flag_backup is not None else {}),
    ) as w:
        if column == "CORRECTED_DATA":
            w.ensure_column(column)
        elif column not in w.colnames():
            raise LineError(f"{ms} has no {column} column")
        state = _state(w, column, CONTSUB_KEYWORD)
        start_row, resuming = 0, False
        if state is not None and state.get("state") == "subtracted":
            raise LineError(
                f"{column} already has a uv continuum fit subtracted (keyword "
                f"{CONTSUB_KEYWORD}: order {state.get('order')}, fitspw "
                f"{state.get('fitspw')!r}); a second fit is refused. Regenerate "
                f"{column} (snel apply) to fit again"
            )
        if state is not None:
            same = {k: state.get(k) for k in record} == record
            if not same:
                raise LineError(
                    f"an interrupted fit with other settings ({state}) stopped at "
                    f"row {state.get('rows_done')}; resume it with those settings "
                    f"or regenerate {column}"
                )
            start_row, resuming = int(state.get("rows_done", 0)), True
            say(f"resuming at row {start_row}")
        spectrum = _has_weight_spectrum(ms, w.table, column)

        def step(lo, m):
            data = w.read(column, lo, m)
            flag = w.read("FLAG", lo, m)
            flag_row = w.read("FLAG_ROW", lo, m)
            weight = w.read("WEIGHT_SPECTRUM" if spectrum else "WEIGHT", lo, m)
            usable = flag | np.asarray(flag_row, bool)[:, None, None]
            residual, new_flag = line_fit.subtract_continuum(
                data, weight, usable, fit, freq, order
            )
            new_flag = (new_flag & ~usable) | flag
            values = {column: residual, "FLAG": new_flag}
            originals = {column: data, "FLAG": flag}
            new_row = np.asarray(flag_row, bool) | wb.flag_row_all(new_flag)
            if not np.array_equal(new_row, flag_row):
                values["FLAG_ROW"] = new_row
                originals["FLAG_ROW"] = flag_row
            return values, originals

        _rewrite(
            w,
            ms,
            column,
            CONTSUB_KEYWORD,
            {**record, "state": "fitting"},
            start_row,
            resuming,
            step,
            say,
            on_chunk,
        )
        nrows = w.nrows
        _put_state(
            w,
            column,
            CONTSUB_KEYWORD,
            {**record, "state": "subtracted", "rows_done": int(nrows)},
        )
    say(f"order {order} continuum over {int(fit.sum())} channels subtracted from "
        f"{column} on {nrows} rows")  # fmt: skip
    return {
        "rows": int(nrows),
        "fit_channels": int(fit.sum()),
        "resumed_from": start_row,
    }


def one_pass(
    ms,
    subtract=True,
    uvlin=None,
    column="CORRECTED_DATA",
    model="MODEL_DATA",
):
    """Issue #221: the pending model subtraction (L5, `subtract`) and uv
    continuum fit (L7, `uvlin`: a dict of `fitspw`, `exclude` and `order`,
    or None) as one transform of each chunk the Doppler regrid (L6) reads,
    so that only the regridded MS is written and `ms` is left as it is.
    A step already recorded in `column` is skipped; an interrupted one is
    refused (finish it step by step). Returns `(prepare, steps)`:
    `prepare(table, lo, n)` gives `{"data", "FLAG", "FLAG_ROW"}` (the
    flags only when the fit runs) for `line_regrid.regrid`, and `steps`
    the records of the steps it does. The values are those the step-by-step
    path writes and the regrid then reads: NumPy's complex64 subtraction,
    then `line_fit.subtract_continuum` on it, stored at the column's type."""
    if column == "DATA":
        raise LineError("the line steps never write DATA; use CORRECTED_DATA")
    with core_ms.open_table(ms) as t:
        names = set(t.columns)
        source = column if column in names else "DATA"
        spectrum = _has_weight_spectrum(ms, t, source)
    sub_state = subtraction_state(ms, column, KEYWORD)
    fit_state = subtraction_state(ms, column, CONTSUB_KEYWORD)
    steps = {}
    if subtract:
        if sub_state is None:
            if model not in names:
                raise LineError(
                    f"{ms} has no {model} column: predict the continuum model first "
                    "(snel selfcal, or gemclean -predict)"
                )
            steps["subtract_model"] = {"one_pass": True, "model": model}
        elif sub_state.get("state") != "subtracted" or sub_state.get("model") != model:
            raise LineError(
                f"{column} records {sub_state}; finish or undo it step by step "
                "(snel line subtract) before a one-pass regrid"
            )
        else:
            steps["subtract_model"] = {"skipped": "already subtracted"}
    elif sub_state is not None:
        raise LineError(
            f"{column} already has {sub_state.get('model', model)} subtracted "
            f"(keyword {KEYWORD}); add it back (snel line subtract --add) or "
            f"regenerate {column}"
        )
    fit = None
    if uvlin is not None:
        want_fit = {
            "order": int(uvlin.get("order", 1)),
            "fitspw": str(uvlin.get("fitspw") or ""),
            "exclude": str(uvlin.get("exclude") or ""),
        }
        if fit_state is None:
            order = want_fit["order"]
            if order < 0:
                raise LineError(f"fit order {order}: give 0 or more")
            _, freq, _ = spectral_window(ms)
            try:
                fit = line_fit.channel_selection(uvlin.get("fitspw") or None, freq)
                if uvlin.get("exclude"):
                    fit &= ~line_fit.channel_selection(uvlin["exclude"], freq)
            except ValueError as exc:
                raise LineError(str(exc)) from None
            if int(fit.sum()) < order + 1:
                raise LineError(
                    f"{int(fit.sum())} line-free channels selected; a fit of order "
                    f"{order} needs at least {order + 1}"
                )
            steps["uvlin"] = {
                "one_pass": True,
                "order": order,
                "fit_channels": int(fit.sum()),
            }
        elif fit_state.get("state") != "subtracted":
            raise LineError(
                f"{column} records an interrupted uv continuum fit ({fit_state}); "
                "finish it step by step (snel line uvcontsub) first"
            )
        elif {k: fit_state.get(k) for k in want_fit} != want_fit:
            raise LineError(
                f"{column} already has {CONTSUB_KEYWORD} (order "
                f"{fit_state.get('order')}, fitspw {fit_state.get('fitspw')!r}), "
                f"which differs from {want_fit}; regenerate {column} (snel apply)"
            )
        else:
            steps["uvlin"] = {"skipped": "already subtracted"}
    elif fit_state is not None:
        raise LineError(
            f"{column} already has a uv continuum fit subtracted (keyword "
            f"{CONTSUB_KEYWORD}); regenerate {column} (snel apply) before "
            "running without uvlin"
        )
    do_sub = steps.get("subtract_model", {}).get("one_pass", False)

    def prepare(table, lo, n):
        data = table.getcol(source, lo, n)
        if do_sub:
            data = np.subtract(
                data, table.getcol(model, lo, n).astype(data.dtype, copy=False)
            )
        if fit is None:
            return {"data": data}
        flag = np.asarray(table.getcol("FLAG", lo, n), bool)
        flag_row = np.asarray(table.getcol("FLAG_ROW", lo, n), bool)
        weight = table.getcol("WEIGHT_SPECTRUM" if spectrum else "WEIGHT", lo, n)
        usable = flag | flag_row[:, None, None]
        residual, new_flag = line_fit.subtract_continuum(
            data, weight, usable, fit, freq, steps["uvlin"]["order"]
        )
        new_flag = (new_flag & ~usable) | flag
        return {
            "data": np.asarray(residual).astype(data.dtype, copy=False),
            "FLAG": new_flag,
            "FLAG_ROW": flag_row | wb.flag_row_all(new_flag),
        }

    return prepare, steps


def subtraction_state(ms, column="CORRECTED_DATA", keyword=KEYWORD):
    """The recorded state (`keyword`, default `SNEL_MODEL_SUBTRACTED`) of
    `column`, or None."""
    from .formats import _aipsio

    description = _aipsio.column_descriptions(Path(ms)).get(column, {})
    return _recorded(description.get("keywords", {}), keyword)


# -- the command line -------------------------------------------------------------


def _configure_subtract(p):
    p.add_argument("ms", help="the Measurement Set, written in place")
    p.add_argument(
        "--add",
        action="store_true",
        help="add the model back (undo a recorded subtraction)",
    )
    p.add_argument(
        "--column", default="CORRECTED_DATA", help="the data column (CORRECTED_DATA)"
    )
    p.add_argument(
        "--model", default="MODEL_DATA", help="the model column (MODEL_DATA)"
    )


def _configure_uvcontsub(p):
    p.add_argument("ms", help="the Measurement Set, written in place")
    p.add_argument(
        "--fitspw",
        default="",
        help="the line-free channels to fit, CASA style: '0:100~400;600~900', "
        "'1400~1410MHz' (default: every channel, as CARACal)",
    )
    p.add_argument(
        "--exclude",
        default="",
        help="channels to leave out of the fit (the line), same syntax",
    )
    p.add_argument("--fitorder", type=int, default=1, help="polynomial order (1)")
    p.add_argument(
        "--column", default="CORRECTED_DATA", help="the data column (CORRECTED_DATA)"
    )


def _configure_regrid(p):
    p.add_argument("ms", help="the Measurement Set (read only)")
    p.add_argument("out", help="the new Measurement Set to write")
    p.add_argument(
        "--outframe", default="BARY", choices=["BARY", "LSRK", "TOPO"], help="(BARY)"
    )
    p.add_argument("--nchan", type=int, help="output channels")
    p.add_argument("--start", help="first output channel: 1.41GHz or -50km/s")
    p.add_argument("--width", help="channel width: 26.123kHz or 5.5km/s")
    p.add_argument(
        "--restfreq",
        default="1.420405752GHz",
        help="rest frequency for velocities (HI: 1.420405752GHz)",
    )
    p.add_argument(
        "--interpolation",
        default="nearest",
        choices=["nearest", "linear"],
        help="(nearest)",
    )
    p.add_argument(
        "--datacolumn",
        default="corrected",
        choices=["corrected", "data", "all"],
        help="corrected: CORRECTED_DATA into DATA (CARACal); all: every data column",
    )
    p.add_argument(
        "--weights",
        default="casa",
        choices=["casa", "propagated"],
        help="casa: CASA mstransform's WEIGHT_SPECTRUM rule (picked or interpolated, "
        "times output over input channel width); propagated: the inverse of the "
        "propagated variance (casa)",
    )
    p.add_argument("--overwrite", action="store_true", help="replace OUT if it exists")


def _configure_doppler_factors(p):
    p.add_argument("ms", help="the Measurement Set (read only)")
    p.add_argument("out", help="the factor file to write")
    p.add_argument(
        "--outframe", default="BARY", choices=["BARY", "LSRK"], help="(BARY)"
    )
    p.add_argument(
        "--field",
        type=int,
        action="append",
        help="FIELD_ID whose rows set the common grid (repeat; default every field)",
    )


def _configure_cube(p):
    p.add_argument("name", help="gemclean's -name: reads <name>-NNNN-<kind>.fits")
    p.add_argument("-o", "--out", help="the cube (default <name>-<kind>-cube.fits)")
    p.add_argument(
        "--kind",
        action="append",
        choices=["image", "residual", "model", "psf", "dirty"],
        help="which products to stack (repeatable; default every one found)",
    )
    p.add_argument("--ms", help="take SPECSYS from this MS's MEAS_FREQ_REF")
    p.add_argument(
        "--specsys", choices=["BARYCENT", "LSRK", "TOPOCENT"], help="SPECSYS to write"
    )
    p.add_argument(
        "--restfreq", default="1.420405752GHz", help="RESTFRQ (HI: 1.420405752GHz)"
    )
    p.add_argument(
        "--velocity", action="store_true", help="a radio velocity axis (VRAD)"
    )
    p.add_argument("--drop-stokes", action="store_true", help="write NAXIS = 3")
    p.add_argument(
        "--keep-empty",
        action="store_true",
        help="keep all-zero channels as zeros (default: blanked to NaN)",
    )
    p.add_argument("--overwrite", action="store_true", help="replace existing cubes")


def _configure_imcontsub(p):
    p.add_argument("cube", help="the line cube (FITS, FREQ axis)")
    p.add_argument(
        "--prefix", help="writes PREFIX-cont.fits and PREFIX-line.fits "
        "(default <cube>-contsub)"
    )  # fmt: skip
    p.add_argument("--mask", help="mask cube, non-zero on the line (e.g. SoFiA-2's)")
    p.add_argument("--order", type=int, default=3, help="spline order (3)")
    p.add_argument(
        "--segments", type=float, default=1000.0, help="knot spacing in km/s (1000)"
    )
    p.add_argument("--seed", type=int, default=0, help="knot jitter seed (0)")
    p.add_argument("--no-jitter", action="store_true", help="knots on the grid")
    p.add_argument(
        "--fit-tol",
        type=float,
        default=0.0,
        help="percent masked above which a spectrum is not fitted (0: fit all)",
    )
    p.add_argument(
        "--blank-noise",
        type=float,
        default=0.0,
        help="make a spectrum NaN when its continuum under the mask is noisier "
        "than this many times the channel noise (0: keep all; above 1 warns)",
    )
    p.add_argument("--overwrite", action="store_true")


def _configure_qa(p):
    p.add_argument("cube", help="the line cube (FITS, FREQ axis)")
    p.add_argument("--ms", help="the MS it was made from: predicted noise, flags")
    p.add_argument("-o", "--out", help="the JSON record (default <cube>-qa.json)")


def _floats(text):
    return [float(v) for v in text.split(",") if v.strip()]


def _ints(text):
    return [int(v) for v in text.split(",") if v.strip()]


def _configure_mask(p):
    p.add_argument("cube", help="the line cube (FITS, 3-D or one Stokes plane)")
    p.add_argument("-o", "--out", help="the mask cube (default <cube>-mask.fits)")
    p.add_argument(
        "--kernels-xy", type=_floats, default=[0.0, 3.0, 6.0],
        help="Gaussian FWHM in pixels, comma-separated, 0 = none (0,3,6)",
    )  # fmt: skip
    p.add_argument(
        "--kernels-z", type=_ints, default=[0, 3, 7, 15],
        help="boxcar widths in channels, odd, comma-separated, 0 = none (0,3,7,15)",
    )  # fmt: skip
    p.add_argument("--threshold", type=float, default=4.0, help="in sigma (4)")
    p.add_argument(
        "--replacement", type=float, default=2.0,
        help="masked voxels become ±this × rms before smoothing; negative: off (2)",
    )  # fmt: skip
    p.add_argument("--statistic", choices=("mad", "std"), default="mad")
    p.add_argument(
        "--flux-range", choices=("negative", "positive", "full"), default="negative"
    )
    p.add_argument("--no-link", action="store_true", help="keep every detected voxel")
    p.add_argument("--min-xy", type=int, default=5, help="linker: pixels (5)")
    p.add_argument("--min-z", type=int, default=5, help="linker: channels (5)")
    p.add_argument(
        "--radius", type=_ints, default=[1, 1, 1],
        help="linker: merge radius z,y,x (1,1,1)",
    )  # fmt: skip
    p.add_argument("--keep-negative", action="store_true")
    p.add_argument(
        "--scale-noise", choices=("none", "spectral"), default="none",
        help="spectral: divide each channel by its own noise first (SoFiA-2 "
        "scaleNoise, CARACal's default)",
    )  # fmt: skip
    p.add_argument(
        "--boxcar-f64", action="store_true",
        help="keep the boxcars' running sums in float64 (default float32; "
        "research/line-precision-547.md)",
    )  # fmt: skip
    p.add_argument("--overwrite", action="store_true")


def _configure_sofia(p):
    p.add_argument("cube", help="the line cube (FITS)")
    p.add_argument("--outdir", required=True, help="SoFiA-2's output directory")
    p.add_argument("--name", help="output file name stem (default the cube's)")
    p.add_argument("--kernels-xy", type=_floats, default=[0.0, 3.0, 6.0])
    p.add_argument("--kernels-z", type=_ints, default=[0, 3, 7, 15])
    p.add_argument("--threshold", type=float, default=4.0)
    p.add_argument(
        "--set", action="append", default=[], metavar="KEY=VALUE",
        help="any other SoFiA-2 parameter, repeated",
    )  # fmt: skip
    p.add_argument("--sofia", help="the SoFiA-2 executable (default sofia on PATH)")


def _configure_transfer(p):
    p.add_argument("ms", help="the line Measurement Set (native channels)")
    p.add_argument(
        "--name", required=True,
        help="the model images: NAME-model.fits or NAME-000k-model.fits",
    )  # fmt: skip
    p.add_argument("--field", default="0", help="FIELD name or id (0)")
    p.add_argument("--channels-out", type=int, default=1, help="model images (1)")
    p.add_argument(
        "--spectral-pol", type=int,
        help="fit a per-pixel polynomial of this degree in frequency and evaluate "
        "it at every channel (default: each channel takes its group's image, as "
        "WSClean -predict)",
    )  # fmt: skip
    p.add_argument("--column", default="MODEL_DATA")


def _field_id(ms, token):
    from . import core_ms

    with core_ms.open_table(Path(ms) / "FIELD") as t:
        names = [str(n) for n in t.getcol("NAME")]
    if token in names:
        return names.index(token)
    if token.isdigit() and int(token) < len(names):
        return int(token)
    raise LineError(f"--field {token}: the MS has {names}")


def _configure_caracal(p):
    p.add_argument("config", help="a CARACal 1.2.2 configuration (or its line section)")


def _configure_image(p):
    p.add_argument("ms", help="the Measurement Set (line MS, one spectral window)")
    p.add_argument("--name", required=True, help="writes NAME-NNNN-<kind>.fits")
    p.add_argument("--channels", help="first~last channel (default every channel)")
    p.add_argument(
        "--batch", type=int, default=16, help="channels per gemclean process (16)"
    )
    p.add_argument(
        "--mask", help="mask cube, one plane per channel (each channel then alone)"
    )
    p.epilog = "gemclean's own options (-size, -scale, -weight, -niter, ...) follow --"


VERBS = {
    "subtract": (
        (
            "MS [--add]: CORRECTED_DATA -= MODEL_DATA, guarded against a second "
            "subtraction (L5, CARACal subtractmodelcol)"
        ),
        _configure_subtract,
    ),
    "uvcontsub": (
        (
            "MS [--fitspw SEL] [--exclude SEL] [--fitorder N]: subtract a polynomial "
            "continuum per row and correlation fitted over line-free channels (L7, "
            "CASA uvcontsub)"
        ),
        _configure_uvcontsub,
    ),
    "regrid": (
        (
            "MS OUT [--outframe BARY] [--nchan N --start F --width W]: Doppler-regrid "
            "to BARY or LSRK on one grid, into a new MS (L6, CASA mstransform regridms)"
        ),
        _configure_regrid,
    ),
    "doppler-factors": (
        (
            "MS OUT [--outframe BARY]: the frame factor of every row, for gemclean "
            "-doppler-factors (Doppler correction in the gridder, no resampled MS; "
            "#226), and the common grid as -doppler-grid"
        ),
        _configure_doppler_factors,
    ),
    "cube": (
        (
            "NAME [--kind image] [--ms MS] [--velocity] [--drop-stokes]: one FITS "
            "cube from gemclean's per-channel files, per-plane beams in a BEAMS "
            "table (L10)"
        ),
        _configure_cube,
    ),
    "imcontsub": (
        (
            "CUBE [--mask MASK] [--segments KMS]: image-plane continuum subtraction, "
            "contsub's per-pixel B-spline (L12, CARACal imcontsub)"
        ),
        _configure_imcontsub,
    ),
    "qa": (
        (
            "CUBE [--ms MS]: per-channel rms against the predicted natural noise, "
            "flag fraction and continuum residual, as JSON (L13)"
        ),
        _configure_qa,
    ),
    "mask": (
        (
            "CUBE [-o MASK]: a 3-D clean mask by smooth+clip and a linker (L9, "
            "SoFiA-2's algorithm, CARACal's kernels)"
        ),
        _configure_mask,
    ),
    "sofia": (
        (
            "CUBE --outdir DIR [--set KEY=VALUE]: run an installed SoFiA-2 for the "
            "source catalogue (L14; GPL-3.0+, a separate program)"
        ),
        _configure_sofia,
    ),
    "transfer-model": (
        (
            "MS --name NAME [--channels-out N] [--spectral-pol K]: predict the "
            "continuum model images into MODEL_DATA at the native channels (L4)"
        ),
        _configure_transfer,
    ),
    "caracal": (
        (
            "CONFIG: map a CARACal 1.2.2 line section onto snelkat's `line` keys, "
            "and name every key snelkat refuses"
        ),
        _configure_caracal,
    ),
    "image": (
        (
            "MS --name NAME [--batch K] [--mask CUBE] -- OPTIONS: a cube by gemclean "
            "in channel batches, each channel as a one-channel run (L8)"
        ),
        _configure_image,
    ),
}


def _cube_command(args, log):
    from . import line_cube, line_regrid

    try:
        rest, _ = line_regrid._quantity(args.restfreq)
        specsys = args.specsys
        if args.ms:
            from_ms = line_cube.specsys_of_ms(args.ms)
            if specsys and specsys != from_ms:
                raise LineError(f"--specsys {specsys}, but {args.ms} is {from_ms}")
            specsys = from_ms
        kinds = args.kind or [
            k for k in line_cube.KINDS if line_cube.channel_files(args.name, k)
        ]
        if not kinds:
            raise LineError(f"no {args.name}-NNNN-<kind>.fits files found")
        if args.out and len(kinds) > 1:
            raise LineError("-o names one cube: give one --kind with it")
        done = {}
        for kind in kinds:
            files = line_cube.channel_files(args.name, kind)
            if not files:
                raise LineError(f"no {args.name}-NNNN-{kind}.fits files found")
            out = args.out or f"{args.name}-{kind}-cube.fits"
            done[kind] = line_cube.assemble(
                files,
                out,
                specsys=specsys,
                restfreq_hz=rest,
                velocity=args.velocity,
                drop_stokes=args.drop_stokes,
                blank_empty=not args.keep_empty,
                overwrite=args.overwrite,
            )
            log(f"line cube: {out}: {done[kind]['planes']} planes")
        return done
    except (line_cube.CubeError, line_regrid.RegridError) as exc:
        raise LineError(str(exc)) from None


def usage():
    lines = ["usage: snel line VERB ...", "", "spectral-line steps:"]
    lines += [f"  {name:10s} {text}" for name, (text, _) in VERBS.items()]
    return "\n".join(lines)


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(usage())
        return None
    verb = argv[0]
    if verb not in VERBS:
        print(f"snel line: unknown verb {verb!r}\n\n{usage()}", file=sys.stderr)
        raise SystemExit(2)
    text, configure = VERBS[verb]
    gemclean_args = []
    if verb == "image" and "--" in argv:
        cut = argv.index("--")
        argv, gemclean_args = argv[:cut], argv[cut + 1 :]
    parser = argparse.ArgumentParser(
        prog=f"snel line {verb}", description=text.split(": ", 1)[1]
    )
    configure(parser)
    args = parser.parse_args(argv[1:])

    def log(line):
        print(line, file=sys.stderr, flush=True)

    try:
        if verb == "subtract":
            return subtract_model(
                args.ms, column=args.column, model=args.model, add=args.add, log=log
            )
        if verb == "uvcontsub":
            return uv_contsub(
                args.ms,
                fitspw=args.fitspw,
                exclude=args.exclude,
                order=args.fitorder,
                column=args.column,
                log=log,
            )
        if verb == "regrid":
            from . import line_regrid

            try:
                rest, _ = line_regrid._quantity(args.restfreq)
                return line_regrid.regrid(
                    args.ms,
                    args.out,
                    frame=args.outframe,
                    nchan=args.nchan,
                    start=args.start,
                    width=args.width,
                    restfreq_hz=rest,
                    interpolation=args.interpolation,
                    datacolumn=args.datacolumn,
                    weights=args.weights,
                    overwrite=args.overwrite,
                    log=log,
                )
            except line_regrid.RegridError as exc:
                raise LineError(str(exc)) from None
        if verb == "doppler-factors":
            from . import line_regrid

            try:
                summary = line_regrid.write_doppler_factors(
                    args.ms, args.out, frame=args.outframe, fields=args.field
                )
            except line_regrid.RegridError as exc:
                raise LineError(str(exc)) from None
            print(json.dumps(summary, indent=2))
            return 0
        if verb == "cube":
            return _cube_command(args, log)
        if verb == "image":
            from . import line_image

            extra = gemclean_args
            channels = None
            if args.channels:
                first, _, last = args.channels.partition("~")
                channels = (int(first), int(last or first) + 1)
            try:
                return line_image.run(
                    args.ms,
                    args.name,
                    extra,
                    channels=channels,
                    batch=args.batch,
                    mask=args.mask,
                    log=log,
                )
            except line_image.LineImageError as exc:
                raise LineError(str(exc)) from None
        if verb == "qa":
            from . import line_qa

            cube = Path(args.cube)
            out = args.out or str(cube.with_name(cube.stem + "-qa.json"))
            try:
                record = line_qa.write(cube, out, args.ms)
            except line_qa.QaError as exc:
                raise LineError(str(exc)) from None
            s = record["summary"]
            log(f"line qa: {out}: {s['planes']} planes"
                + (f", median rms/predicted {s['median_ratio']:.3f}"
                   if "median_ratio" in s else ""))  # fmt: skip
            return record
        if verb == "transfer-model":
            from . import line_transfer

            try:
                return line_transfer.transfer(
                    args.ms, args.name, _field_id(args.ms, args.field),
                    channels_out=args.channels_out, spectral_pol=args.spectral_pol,
                    column=args.column, log=log,
                )  # fmt: skip
            except line_transfer.TransferError as exc:
                raise LineError(str(exc)) from None
        if verb == "caracal":
            import yaml

            from . import line_stage

            try:
                result = line_stage.caracal_command(args.config)
            except line_stage.LineStageError as exc:
                raise LineError(str(exc)) from None
            print(yaml.safe_dump({"line": result["line"]}, sort_keys=False), end="")
            for text in result["refused"]:
                log(f"refused: {text}")
            return result
        if verb == "mask":
            from . import line_mask

            cube = Path(args.cube)
            out = args.out or str(cube.with_name(cube.stem + "-mask.fits"))
            if len(args.radius) != 3:
                raise LineError("--radius: three values, z,y,x")
            try:
                record = line_mask.make(
                    cube, out,
                    kernels_xy=args.kernels_xy, kernels_z=args.kernels_z,
                    threshold=args.threshold, replacement=args.replacement,
                    statistic=args.statistic, flux_range=args.flux_range,
                    link=not args.no_link, radius=args.radius,
                    min_xy=args.min_xy, min_z=args.min_z,
                    keep_negative=args.keep_negative, scale_noise=args.scale_noise,
                    overwrite=args.overwrite, boxcar_f64=args.boxcar_f64,
                )  # fmt: skip
            except line_mask.MaskError as exc:
                raise LineError(str(exc)) from None
            sources = record.get("linker", {}).get("sources")
            log(f"line mask: {out}: {record['voxels']} voxels"
                + (f", {sources} sources" if sources is not None else ""))  # fmt: skip
            return record
        if verb == "sofia":
            from . import line_mask

            try:
                return line_mask.sofia(
                    args.cube, args.outdir, name=args.name,
                    kernels_xy=args.kernels_xy, kernels_z=args.kernels_z,
                    threshold=args.threshold, extra=args.set, binary=args.sofia,
                    log=log,
                )  # fmt: skip
            except line_mask.MaskError as exc:
                raise LineError(str(exc)) from None
        if verb == "imcontsub":
            from . import line_imcontsub

            try:
                out = line_imcontsub.subtract(
                    args.cube,
                    prefix=args.prefix,
                    mask=args.mask,
                    order=args.order,
                    segments_kms=args.segments,
                    seed=args.seed,
                    jitter=not args.no_jitter,
                    fit_tol=args.fit_tol,
                    overwrite=args.overwrite,
                    blank_noise=args.blank_noise,
                )
            except line_imcontsub.ImContSubError as exc:
                raise LineError(str(exc)) from None
            log(f"line imcontsub: {out['line']}")
            for warning in line_imcontsub.warnings(out):
                log(warning)
            return out
    except LineError as exc:
        print(f"snel line {verb}: refused\n{exc}", file=sys.stderr)
        raise SystemExit(2) from None
    return None
