# SPDX-License-Identifier: GPL-3.0-or-later
"""CARACal's cross-calibration chain in C1's order (research/c1-calibration-chain.md).

`primary(ms, ...)` (task C2c, research/c2c-bandpass.md part 3; C1 section
1.3, solve steps 1-3) solves, on one field:

1. K by `rang.cal_delay.gaincal` (`delay_and_offset` by default), nothing
   pre-applied and no `uvrange` (CARACal passes `uvrange` to G, B and
   polcal only);
2. G (`calmode='ap'`) by `rang.cal_gain.gaincal` with K pre-applied;
3. B by `rang.cal_bandpass.bandpass` with K and G pre-applied;

each with `interp='linear'`, and returns the three tables with their
solutions. The K table holds the delays only; G absorbs K's phase offsets.
This is CASA-style sequential calibration: no joint solve of the chain.

`run(ms, terms, ...)` (task C2e, research/c2e-calibrate.md) runs a whole
sequence of terms, as `rang-core calibrate` does and as CARACal's
`crosscal_worker.solve` orders them (C1 steps 1 to 8): K, G, B and F solves,
each with its listed tables pre-applied, and A steps. Every term is a dict
(`run`'s docstring); a term with several fields is solved per field and the
tables appended, as CASA's iteration over fields. F is CARACal's: G on the
secondary fields against `smodel`, appended to a copy of a primary G table,
then `fluxscale(reference=<that table's fields>, transfer='')`
(`rang.cal_fluxscale.bootstrap`). A is CARACal's `auto_flagging` with C1's
replacement O1: the section's last table of each type applied to its fields
(`rang.applycal.applycal`, `calflag`, CORRECTED_DATA), then the Tricolour
port on CORRECTED_DATA of those fields, its flags OR'd into FLAG.
`a_tables(...)` is CARACal's choice of tables for an A step
(`get_caltab_final` and `get_last_gain`).

Task C6w (research/c6w-polwire.md): `run` also solves CARACal's strategy-1
polarisation terms Gpol, KCROSS, Xf and Df (`rang.cal_pol`), Df's table
clipped as CARACal's `flagdata(mode='clip')`.

K tables hold delays only (C2c decision 2): a K table applied without a G
or F after it leaves K's phase offsets in the data, and `run` records a
warning wherever that happens.
"""

import contextlib
import copy
import hashlib
import os
from pathlib import Path

import numpy as np

from . import (
    applycal,
    cal_bandpass,
    cal_delay,
    cal_fluxscale,
    cal_gain,
    cal_pol,
    cal_select,
    core_flag,
    core_malloc,
    core_ms,
    core_profile,
    core_writeback,
)
from .formats import caltable

SOLVED = ("K", "G", "B", "F")
POLARISATION = ("Gpol", "KCROSS", "Xf", "Df")  # task C6w, `rang.cal_pol`
K_ALONE = (
    "K applied without a later G or F: rang's K table holds the delays only and "
    "its phase offsets are left for G (research/c2c-bandpass.md, decision 2)"
)


# The solve types `run`'s `solve_calwt` takes (task calwt-terms).
CALWT_TYPES = frozenset({"K", "G", "Gpol", "KCROSS", "Df"})


def primary(
    ms,
    *,
    field_id=0,
    refant=0,
    k_solint="inf",
    g_solint="inf",
    b_solint="inf",
    k_combine="",
    g_combine="",
    b_combine="scan",
    uvrange="",
    minsnr=3.0,
    minblperant=4,
    fillgaps=0,
    refantmode="flex",
    k_kind="delay_and_offset",
    model_column="MODEL_DATA",
    model=None,
    max_iterations=50,
    stop_criterion=1e-7,
    stop_fraction=0.99,
):
    """K, G, B on one field of `ms`: returns `{"K": (table, sol, info),
    "G": ..., "B": ...}`. `uvrange` reaches G and B only."""
    common = {
        "field_id": field_id,
        "refant": refant,
        "model_column": model_column,
        "model": model,
        "max_iterations": max_iterations,
        "stop_criterion": stop_criterion,
        "stop_fraction": stop_fraction,
    }
    k = cal_delay.gaincal(ms, solint=k_solint, combine=k_combine, kind=k_kind, **common)
    g = cal_gain.gaincal(
        ms, solint=g_solint, combine=g_combine, calmode="ap", refantmode=refantmode,
        minsnr=minsnr, minblperant=minblperant, uvrange=uvrange, gaintable=[k[0]],
        interp="linear", **common,
    )  # fmt: skip
    b = cal_bandpass.bandpass(
        ms, solint=b_solint, combine=b_combine, refantmode=refantmode, minsnr=minsnr,
        minblperant=minblperant, fillgaps=fillgaps, uvrange=uvrange,
        gaintable=[k[0], g[0]], interp="linear", **common,
    )  # fmt: skip
    return {"K": k, "G": g, "B": b}


# -- the whole sequence (task C2e) --------------------------------------------------


def a_tables(history):
    """The tables an A step applies, as CARACal's `get_caltab_final` with
    `get_last_gain`: from `history`, the `(name, type)` pairs of the tables
    the section has pre-applied or solved so far in order, the last of each
    type; of G and F only the later one. Returns names in `history` order."""
    last = {}
    for i, (_, kind) in enumerate(history):
        last[kind] = i
    if "G" in last and "F" in last:
        del last["G" if last["F"] > last["G"] else "F"]
    return [history[i][0] for i in sorted(last.values())]


def k_alone(kinds):
    """Whether a list of applied table types holds K but no G or F."""
    kinds = set(kinds)
    return "K" in kinds and not ({"G", "F"} & kinds)


def _sha(table):
    """SHA-256 of a table's main cells (for summaries; gates read the files)."""
    digest = hashlib.sha256()
    for name in sorted(table.main):
        digest.update(name.encode())
        for cell in table.main[name]:
            if cell is None:
                digest.update(b"-")
            else:
                digest.update(np.ascontiguousarray(cell).tobytes())
    return digest.hexdigest()


def _rows_of(ms, field_id, scan):
    nrow, nchan = cal_fluxscale._field_rows(ms, field_id, 0, scan)
    return nrow, nchan


def _selection(ms, term, field_id, common):
    """The `scan` argument of `term`'s solve on `field_id` (issue #74,
    `rang.cal_select`): calibrate's own scan list (or None) when the term
    has no `scan` or `timerange`, else a RowSelection that must keep a row
    of the field."""
    sel = cal_select.for_term(common.get("scan"), term)
    if isinstance(sel, cal_select.RowSelection):
        with core_ms.open_table(ms) as t:
            fields = t.getcol("FIELD_ID")
        if not sel.keep(ms, fields == field_id).any():
            raise ValueError(
                f"{term['type']} {term['name']}: {sel.setting()} selects no rows "
                f"of field {field_id}"
            )
    return sel


def _solve_one(ms, term, field_id, tables, common):
    """One K, G or B solve on one field: `(CalTable, solution, info)`."""
    kind = term["type"]
    kwargs = dict(common)
    kwargs.update(
        field_id=field_id,
        solint=term["solint"],
        combine=term["combine"],
        refant=term["refant"],
        refantmode=term["refantmode"],
        minsnr=term["minsnr"],
        minblperant=term["minblperant"],
        uvrange=term["uvrange"],
        gaintable=[tables[n]["table"] for n in term["preapply"]],
        interp=list(term["interp"]) or "linear",
        max_iterations=term["max_iterations"],
        stop_criterion=term["stop_criterion"],
        stop_fraction=term["stop_fraction"],
    )
    sel = _selection(ms, term, field_id, common)
    if sel is not None:
        kwargs["scan"] = sel
    if term["model"] == "unit":
        nrow, nchan = _rows_of(ms, field_id, sel)
        kwargs["model"] = cal_fluxscale.smodel_view(nrow, nchan)
    if kind != "G":
        kwargs.pop("average_freq", None)  # task E2: G-type solves only
        kwargs.pop("casa_phase_weights", None)  # task A3: G-type solves only
    kwargs.pop("xf_calwt", None)  # task xf-gap: Xf solves only
    if kind in kwargs.pop("solve_calwt", ()):
        kwargs["solve_calwt"] = True  # task calwt-terms: K and G solves
    if kind != "B":
        kwargs.pop("model_divided", None)  # task e2a-3b-diag: B solves only
    if kind != "K":
        kwargs.pop("zero_start", None)  # calchain-floor: K solves only
    if kind != "K" or term.get("kind", "delay_and_offset") != "delay_and_offset":
        kwargs.pop("k_error", None)  # issue #101: delay_and_offset K solves only
    if not kwargs["gaintable"]:
        kwargs["gaintable"] = ()
        kwargs["interp"] = "linear"
    if kind == "K":
        return cal_delay.gaincal(
            ms, kind=term.get("kind", "delay_and_offset"), **kwargs
        )
    if kind == "G":
        return cal_gain.gaincal(ms, calmode=term["calmode"], **kwargs)
    if kind == "B":
        return cal_bandpass.bandpass(ms, fillgaps=term["fillgaps"], **kwargs)
    raise ValueError(f"not a solved term: {kind}")


def _solve_pol(ms, term, field_id, tables, common):
    """One Gpol, KCROSS, Xf or Df solve on one field (task C6w,
    `rang.cal_pol`): `(CalTable, record)`."""
    kind = term["type"]
    gaintable = [tables[n]["table"] for n in term["preapply"]]
    kwargs = {
        "field_id": field_id,
        "solint": term["solint"],
        "combine": term["combine"],
        "uvrange": term["uvrange"],
        "gaintable": gaintable or (),
        "interp": (list(term["interp"]) or "linear") if gaintable else "linear",
        "frame": term.get("frame", "casa"),
        "receptor_angle": term.get("receptor_angle"),
        "model_column": term.get("model_column", common["model_column"]),
        # Issue #477: a solve with pre-applied tables takes its weights from
        # SIGMA (`cal_pol._PolField.prepare`); without a weight column the
        # field does not read (and the field cache does not copy) one.
        "weight_column": None if gaintable else common["weight_column"],
    }
    sel = _selection(ms, term, field_id, common)
    if sel is not None:
        kwargs["scan"] = sel
    if common.get("budget") is not None:
        kwargs["budget"] = common["budget"]
    if common.get("average_time"):
        kwargs["average_time"] = True
    if kind == "Gpol" and common.get("average_freq"):
        kwargs["average_freq"] = True  # task E2: G-type solves only
    if kind == "Gpol" and common.get("casa_phase_weights"):
        kwargs["casa_phase_weights"] = common["casa_phase_weights"]  # A3, #428
    if kind == "Xf" and common.get("xf_calwt"):
        kwargs["calwt"] = True  # task xf-gap: CASA's calwt solve weights
    if kind in common.get("solve_calwt", ()):
        kwargs["solve_calwt"] = True  # task calwt-terms: Gpol, KCROSS, Df
    if term["model"] == "unit":
        nrow, nchan = _rows_of(ms, field_id, sel)
        kwargs["model"] = cal_fluxscale.smodel_view(nrow, nchan)
    elif term["model"] == "qu":
        # Issue #97: CARACal's smodel [1, Q, U, 0] from an Xfparang+QU table.
        q, u = np.asarray(
            tables[term["qu_from"]]["table"].keywords["QU"]["QU"], float
        ).reshape(2, -1)[:, 0]
        nrow, nchan = _rows_of(ms, field_id, sel)
        kwargs["model"] = cal_fluxscale.smodel_view(nrow, nchan, (1.0, q, u, 0.0))
    record = {"field_id": int(field_id)}
    if kind == "Gpol":
        table, sol, info = cal_pol.gpol(
            ms,
            refant=term["refant"],
            refantmode=term["refantmode"],
            minsnr=term["minsnr"],
            minblperant=term["minblperant"],
            parang=term.get("parang", True),
            **kwargs,
        )
        record.update(_solution_record(sol, info, field_id))
        return table, record
    kwargs["parang"] = term.get("parang", True)
    if kind == "KCROSS":
        table, sol, ld = cal_pol.kcross(
            ms,
            refant=term["refant"],
            estimator=term.get("estimator", "casa"),
            skip_channels=term.get("skip_channels"),
            **kwargs,
        )
        _note_pol(record, sol)
        record.update(
            rows=len(ld.rows),
            intervals=len(ld.keys),
            delay_ns=[float(v) for v in sol.delay_ns],
            err_ns=[float(v) for v in sol.err_ns],
            estimator=sol.settings["estimator"],
        )
        return table, record
    if kind == "Xf" and term.get("poltype") == "Xfparang+QU":
        kwargs.pop("budget", None)  # issue #97: one load (Q, U span channels)
        table, sol, ld = cal_pol.xfparang_qu(ms, **kwargs)
        _note_pol(record, sol)
        record.update(
            rows=len(ld.rows),
            intervals=len(ld.keys),
            poltype="Xfparang+QU",
            flagged_fraction=float((~sol.ok).mean()),
            **{k: sol.settings[k] for k in ("q", "u", "p", "chi_deg")},
        )
        return table, record
    if kind == "Xf":
        if term.get("branch") is not None:
            kwargs["branch"] = term["branch"]  # issue #527
        table, sol, ld = cal_pol.xf(ms, **kwargs)
        _note_pol(record, sol)
        record.update(
            rows=len(ld.rows),
            intervals=len(ld.keys),
            flagged_fraction=float((~sol.ok).mean()),
        )
        for key in ("branch_jumps", "branch_moved"):
            if key in sol.settings:
                record[key] = sol.settings[key]
        return table, record
    if kind == "Df":
        if term.get("poltype") is not None:
            kwargs["poltype"] = term["poltype"]  # issue #97
            record["poltype"] = term["poltype"]
        if term.get("exact"):
            kwargs["exact"] = True  # issue #418
            record["exact"] = True
        table, sol, ld = cal_pol.df(
            ms,
            refant=None if term.get("reference") == "none" else term["refant"],
            minsnr=term["minsnr"],
            minblperant=term["minblperant"],
            min_data_fraction=term.get("min_data_fraction"),
            **kwargs,
        )
        _note_pol(record, sol)
        record.update(
            rows=len(ld.rows),
            intervals=len(ld.keys),
            flagged_fraction=float(sol.flags.mean()),
            gauge_fixed=sol.gauge_fixed,
            data_fraction_flagged_channels=sol.settings.get(
                "data_fraction_flagged_channels", 0
            ),
        )
        return table, record
    raise ValueError(f"not a polarisation term: {kind}")


def _note_pol(record, sol):
    """A polarisation solve's non-finite count in its record (issue #507)."""
    cal_gain._note_nonfinite(record, sol.settings.get(cal_gain.NONFINITE, 0))


def _note_step(step, counts, say):
    """Issue #507: a solve step's non-finite cells (`counts`, one per field
    or window) summed into `step`, with a warning, when there are any."""
    n = sum(counts)
    if not n:
        return
    text = cal_gain.nonfinite_message(n, f"{step['type']} {step['name']}")
    step[cal_gain.NONFINITE] = int(n)
    step.setdefault("warnings", []).append(text)
    say(f"warning: {text}")


# The columns the solves and A steps read per field (issue #78): the cells
# and the row metadata (`rang.cal_gain.META_COLUMNS`); the data and model
# columns are added by `_field_cache`.
CACHED_COLUMNS = (
    "FLAG",
    "WEIGHT_SPECTRUM",
    "SIGMA_SPECTRUM",
    "WEIGHT",
    "SIGMA",
    *cal_gain.META_COLUMNS,
    "DATA_DESC_ID",
)


def _field_cache(ms, terms, common, executor=None):
    """`rang.core_fieldcache.active` on the rows of every field the terms
    use (within calibrate's `scan`), so that each field's columns are read
    from the MS once per run (issue #78); results are unchanged."""
    from . import core_fieldcache

    fields = sorted({int(f) for t in terms for f in t["fields"]})
    if not core_fieldcache.enabled() or not fields:
        return contextlib.nullcontext()
    with core_ms.open_table(ms) as t:
        field_id = np.asarray(t.getcol("FIELD_ID"))
        keep = np.isin(field_id, fields)
        if common.get("scan") is not None:
            keep &= np.isin(np.asarray(t.getcol("SCAN_NUMBER")), common["scan"])
    rows = np.flatnonzero(keep)
    columns = {*CACHED_COLUMNS, "DATA", common["model_column"]}
    columns.update(t["model_column"] for t in terms if t.get("model_column"))
    if common.get("weight_column"):
        columns.add(common["weight_column"])
    # Issue #79: FLAG and FLAG_ROW writes held until the run ends, when no
    # worker process reads the MS meanwhile.
    defer = ("FLAG", "FLAG_ROW") if executor is None or executor.inline else ()
    return core_fieldcache.active(ms, rows, field_id[rows], columns, defer=defer)


@contextlib.contextmanager
def _profiled(step, say):
    """Issue #312: `step` gets the block's `seconds` (total, read, prepare,
    solve, write; `rang.core_profile`) and `io` (reads, rows and bytes read
    and written), and the time is logged."""
    with core_profile.profile() as prof:
        try:
            yield prof
        finally:
            step.update(prof.record())
            sec = step["seconds"]
            say(
                f"{step['type']} {step['name']}: {sec['total']:.1f} s (read "
                f"{sec['read']:.1f}, prepare {sec['prepare']:.1f}, solve "
                f"{sec['solve']:.1f}, write {sec['write']:.1f})"
            )


def _solution_record(sol, info, field_id):
    flags = np.asarray(sol.flags)
    out = {
        "field_id": int(field_id),
        "rows": int(info["rows"]),
        "intervals": len(info["intervals"]),
        "flagged_fraction": float(flags.mean()),
    }
    for key in ("iterations", "converged_fraction", "used_alternate_refant"):
        if hasattr(sol, key):
            value = getattr(sol, key)
            out[key] = value if isinstance(value, (bool, int, float)) else str(value)
    if "solver_flags" in info:  # issue #58
        out["solver_flags"] = info["solver_flags"]
    settings = getattr(sol, "settings", None) or {}
    if cal_gain.NONFINITE in settings:  # issue #507
        out[cal_gain.NONFINITE] = int(settings[cal_gain.NONFINITE])
    if "zero_start_intervals" in settings:  # research/k-ambiguity.md
        out["zero_start_intervals"] = [int(i) for i in settings["zero_start_intervals"]]
    if settings.get("half_period_delays"):  # research/k-ambiguity.md
        out["half_period_delays"] = settings["half_period_delays"]
    return out


# -- the A step's flagger (C1's O1) ------------------------------------------------

FLAG_META = ("FIELD_ID", "DATA_DESC_ID", "SCAN_NUMBER", "ANTENNA1", "ANTENNA2", "TIME")


def flag_ahead(env=None):
    """False when `RANG_FLAG_AHEAD` is `0` (or `off`, `false`, `no`)."""
    value = (os.environ if env is None else env).get("RANG_FLAG_AHEAD", "1")
    return value.strip().lower() not in ("0", "off", "false", "no")


def _flag_setup(ms):
    """What every `core_flag.flag_rows` call of `flag_corrected` on `ms`
    gets besides its rows: the MS layout, the antenna positions, the
    channels and the correlation types."""
    lay = core_writeback.layout(ms)
    with core_ms.open_table(ms / "ANTENNA") as t:
        positions = np.asarray(t.getcol("POSITION"), np.float64)
    with core_ms.open_table(ms / "SPECTRAL_WINDOW") as t:
        chan_freq = np.asarray(t.getcol("CHAN_FREQ", 0, 1)[0], np.float64)
        chan_width = np.asarray(t.getcol("CHAN_WIDTH", 0, 1)[0], np.float64)
    return {
        "lay": lay,
        "positions": positions,
        "chan_freq": chan_freq,
        "chan_width": chan_width,
        "corr": np.asarray(lay["corr_type"], np.int32),
    }


def _flag_groups(meta, fields, scan):
    """`flag_corrected`'s groups: the MS rows of `fields` (and `scan`), the
    (field, data description, scan) of each group in order, and each row's
    group."""
    keep = np.isin(meta["FIELD_ID"], list(fields))
    if scan is not None:
        keep &= np.isin(meta["SCAN_NUMBER"], [int(s) for s in np.atleast_1d(scan)])
    rows = np.flatnonzero(keep)
    key = np.stack(
        [
            meta["FIELD_ID"][rows],
            meta["DATA_DESC_ID"][rows],
            meta["SCAN_NUMBER"][rows],
        ],
        axis=1,
    )
    uniq, inverse = (
        np.unique(key, axis=0, return_inverse=True)
        if len(rows)
        else (np.zeros((0, 3), int), np.zeros(0, int))
    )
    return rows, uniq, np.asarray(inverse).reshape(-1)


def _flag_call(kernel, data, flag, meta, block, setup, strategies, masks, time_grid):
    """`flag_corrected`'s call of the flagger (`kernel`: `core_flag.flag_rows`
    or its untimed form) on the rows `block`."""
    return kernel(
        data,
        flag,
        meta["ANTENNA1"][block],
        meta["ANTENNA2"][block],
        meta["TIME"][block],
        setup["positions"],
        setup["chan_freq"],
        setup["chan_width"],
        setup["corr"],
        strategies,
        masks=masks,
        want_intensity=False,
        want_stages=False,
        time_grid=time_grid,
    )


@core_profile.timed("solve")
def _flag_wait(future):
    """A flag job's result, the wait counted as the step's solve time (the
    job itself runs untimed on a worker thread)."""
    return future.result()


def _flag_job(data, flag, meta, block, setup, strategies, masks):
    """One group's flag call for `FlagAhead`, on a worker thread: the
    sha256 of the FLAG it was given, the flags it found and whether they
    are packed (the Tricolour port gives every correlation of a channel the
    same flag: one bit per row and channel then)."""
    kernel = core_flag.flag_rows_untimed
    found = _flag_call(kernel, data, flag, meta, block, setup, strategies, masks, None)[
        "flags"
    ]
    digest = hashlib.sha256(np.ascontiguousarray(flag)).digest()
    if found.shape[2] and np.array_equal(
        found, np.broadcast_to(found[:, :, :1], found.shape)
    ):
        return digest, np.packbits(found[:, :, 0], axis=1), True
    return digest, found, False


# Flag calls of `FlagAhead` running at once. One: the call already uses the
# core's threads (research/results/asec-521/README.md, section 1).
FLAG_AHEAD_WORKERS = 1
# `FlagAhead` is not used when the memory limit leaves `applycal` chunks of
# less than this share of the rows it was given.
FLAG_AHEAD_MIN_CHUNK = 0.25


class FlagAhead:
    """Issue #521: an A step's flagger fed from `applycal`'s chunks.

    `flag_corrected` read back the column `applycal` had just written and
    flagged its groups one after the other, after the whole apply. With a
    `FlagAhead` given to both (`applycal(..., pass_rows=ahead.chunk_rows,
    tap=ahead.tap)`, then `flag_corrected(..., ahead=ahead)`), the output
    column's and FLAG's values of each group's rows are copied from the
    chunks as `applycal` is about to write them (the bytes `flag_corrected`
    would read back), and the group's `core_flag.flag_rows` call starts on
    a worker thread as soon as its last row has come, while `applycal`
    reads, corrects and writes the next chunks. `flag_corrected` reads FLAG
    of each group as before and, when it is the FLAG the call was given
    (by its sha256), takes the call's flags from here instead of reading
    the column and flagging; it writes FLAG as before. Every call gets the
    arguments of `flag_corrected`'s own, so the flags, the order of the
    writes and the summary are the same. `applycal` still writes its column.

    Memory: a group being collected, waiting or in the flagger counts as
    the flag stage's bytes per cell (`core_chunks.CELL_BYTES["flag"]`), a
    finished one as the flags held for it (a bit per row and channel),
    until `flag_corrected` takes it. With `max_rows` (the rows the flag
    stage holds under the memory limit) the largest group, the finished
    flags of the others and one `applycal` chunk share that memory:
    `chunk_rows` is cut to what is left for the apply (`self.chunk_rows`),
    and nothing is collected (`self.enabled` False) when that is less than
    `FLAG_AHEAD_MIN_CHUNK` of the rows given or a group has more than
    `max_rows` rows (it is flagged in baseline blocks). Without `max_rows`
    three groups of the largest size are held at most. `tap` waits for the
    running call when a new group does not fit (the wait is the step's
    solve time). A group that still does not fit, whose rows did not all
    come through `tap` once, or whose FLAG in the MS is not the one the
    call was given is left to `flag_corrected`, which reads and flags it as
    before."""

    def __init__(
        self,
        ms,
        fields,
        strategies,
        *,
        masks=None,
        scan=None,
        chunk_rows=None,
        max_rows=None,
        workers=None,
    ):
        from concurrent.futures import ThreadPoolExecutor

        from . import core_chunks

        ms = Path(ms)
        self._setup = _flag_setup(ms)
        self._strategies = strategies
        if masks is None:  # as `core_flag.flag_rows` loads them
            masks = [
                core_flag.load_static_mask(p) for p in core_flag.static_mask_files()
            ]
        self._masks = masks
        with core_ms.open_table(ms) as t:
            self._meta = {k: t.getcol(k) for k in FLAG_META}
        rows, uniq, inverse = _flag_groups(self._meta, fields, scan)
        nrows = len(self._meta["FIELD_ID"])
        cell = tuple(int(c) for c in self._setup["lay"]["cell"])
        cells = int(np.prod(cell))
        self._cell = cell
        self._group = np.full(nrows, -1, np.int64)
        self._slot = np.zeros(nrows, np.int64)
        self._jobs = []
        for i in range(len(uniq)):
            idx = rows[inverse == i]
            self._group[idx] = i
            self._slot[idx] = np.arange(len(idx))
            self._jobs.append(
                {
                    "rows": idx,
                    "state": "waiting",
                    "got": None,
                    "data": None,
                    "flag": None,
                    "future": None,
                    "held": 0,
                }
            )
        self._flight = core_chunks.CELL_BYTES["flag"] * cells
        sizes = [len(j["rows"]) for j in self._jobs]
        largest = max(sizes, default=0)
        given = int(chunk_rows or core_writeback.chunk_rows_for(cell))
        self.chunk_rows = chunk_rows  # for `applycal`
        self.enabled = bool(sizes)
        if max_rows is None:
            self._limit = 3 * largest * self._flight
        elif largest > max_rows:
            self.enabled = False
        else:
            # the largest group in the flagger, the finished flags of all
            # (a bit per row and channel) and the apply's chunk
            packed = sum(sizes) * -(-cell[0] // 8)
            self._limit = largest * self._flight + packed
            left = int(max_rows) * self._flight - self._limit
            fit = left // (core_chunks.CELL_BYTES["apply"] * cells)
            if fit < max(1, FLAG_AHEAD_MIN_CHUNK * given):
                self.enabled = False
            elif fit < given:
                self.chunk_rows = int(fit)
        if not self.enabled:
            self._group[:] = -1
            self._limit = 0
        self._held = 0
        self.taken = 0  # groups `flag_corrected` took from here
        self.peak_bytes = 0  # the largest count of held bytes
        self._pool = ThreadPoolExecutor(
            max_workers=max(1, int(workers or FLAG_AHEAD_WORKERS)),
            thread_name_prefix="rang-flag",
        )

    # -- accounting ------------------------------------------------------------
    def _settle(self):
        """Finished calls count as the flags held for them."""
        for job in self._jobs:
            if job["state"] != "running" or not job["future"].done():
                continue
            job["state"] = "done"
            done = 0
            if job["future"].exception() is None:
                done = int(job["future"].result()[1].nbytes)
            self._held += done - job["held"]
            job["held"] = done

    def _admit(self, job):
        """Whether `job`'s rows may be collected: its bytes fit under the
        limit, if need be after the running calls have finished."""
        cost = len(job["rows"]) * self._flight
        while True:
            self._settle()
            if self._held + cost <= self._limit:
                break
            running = [j for j in self._jobs if j["state"] == "running"]
            if not running:
                return False
            # a failed call's error is raised when the group is taken
            with contextlib.suppress(Exception):
                _flag_wait(running[0]["future"])
        job["held"] = cost
        self._held += cost
        self.peak_bytes = max(self.peak_bytes, self._held)
        return True

    def _drop(self, job):
        """`job` is left to `flag_corrected`; a call already running ends
        unused."""
        job["state"] = "dropped"
        job["data"] = job["flag"] = job["got"] = None
        if job["future"] is not None:
            job["future"].cancel()
            return  # its bytes are counted until the pool closes
        self._held -= job["held"]
        job["held"] = 0

    # -- the two ends ----------------------------------------------------------
    def tap(self, start, out, flag):
        """`applycal`'s `tap`: copy the rows of collected groups out of one
        chunk's output column and FLAG, and start the flagger on every group
        that is complete."""
        if flag is None:  # a fresh column's chunk without a selected row
            return
        start, n = int(start), len(out)
        group = self._group[start : start + n]
        if not len(group) or group.max() < 0:
            return
        for i in np.unique(group[group >= 0]):
            job = self._jobs[int(i)]
            if job["state"] == "dropped":
                continue
            if job["state"] not in ("waiting", "collecting"):
                # rows of a group already handed to the flagger are written
                # again: what it was given is not what the MS will hold
                self._drop(job)
                continue
            at = np.flatnonzero(group == i)
            if job["state"] == "waiting":
                if tuple(out.shape[1:]) != self._cell or not self._admit(job):
                    self._drop(job)
                    continue
                job["state"] = "collecting"
                size = (len(job["rows"]), *self._cell)
                job["data"] = np.empty(size, np.complex64)
                job["flag"] = np.empty(size, bool)
                job["got"] = np.zeros(size[0], bool)
            slots = self._slot[start + at]
            if job["got"][slots].any():  # a row came twice
                self._drop(job)
                continue
            whole = len(at) == n
            job["data"][slots] = out if whole else out[at]
            job["flag"][slots] = flag if whole else flag[at]
            job["got"][slots] = True
            if job["got"].all():
                job["future"] = self._pool.submit(
                    _flag_job,
                    job["data"],
                    job["flag"],
                    self._meta,
                    job["rows"],
                    self._setup,
                    self._strategies,
                    self._masks,
                )
                # the call holds the arrays, until it returns
                job["data"] = job["flag"] = job["got"] = None
                job["state"] = "running"

    def take(self, index, block, flag):
        """The flagger's flags (rows, channels, 1 or the correlations) of
        group `index` with the rows `block`, whose FLAG now reads `flag`,
        waiting for its call; None when the group was not collected or its
        call was given another FLAG (`flag_corrected` then reads the column
        and flags). A failed call's error is raised here."""
        job = self._jobs[index] if index < len(self._jobs) else None
        if job is None or job["state"] not in ("running", "done"):
            return None
        if not np.array_equal(job["rows"], block):
            self._drop(job)
            return None
        try:
            digest, found, packed = _flag_wait(job["future"])
        finally:
            self._settle()
            job["state"] = "taken"
            self._held -= job["held"]
            job["held"] = 0
            job["future"] = None
        if hashlib.sha256(np.ascontiguousarray(flag)).digest() != digest:
            return None
        self.taken += 1
        if packed:
            found = np.unpackbits(found, axis=1, count=self._cell[0])
            return found.view(bool)[:, :, None]
        return found

    def close(self):
        """End the worker thread; calls not yet started are dropped."""
        self._pool.shutdown(wait=True, cancel_futures=True)
        for job in self._jobs:
            job["data"] = job["flag"] = job["got"] = job["future"] = None


def flag_corrected(
    ms,
    fields,
    strategies,
    *,
    masks=None,
    scan=None,
    column="CORRECTED_DATA",
    chunk_rows=None,
    flag_backup=core_writeback.DEFAULT_BACKUP,
    stage="calibrate",
    max_rows=None,
    ahead=None,
):
    """C1's O1: the Tricolour port (`core_flag.flag_rows`) on `column` of the
    rows of `fields` (and `scan`), per field, data description and scan as
    Tricolour groups them; the result OR'd into FLAG. Returns a summary.
    `max_rows` (task W3b, research/w3b-chainchunks.md): a group with more
    rows is flagged in blocks of consecutive baselines on the group's time
    grid, as `rang-core flag` (task W3), with the same flags. `ahead`
    (issue #521): the `FlagAhead` (made with these `fields`, `scan` and
    `max_rows`) that was `applycal`'s `tap` while it wrote `column`; a group
    it holds is not read and flagged here."""
    from . import core_chunks

    ms = Path(ms)
    setup = _flag_setup(ms)
    lay = setup["lay"]
    cells = int(np.prod(lay["cell"]))
    names = FLAG_META
    groups, blocks = [], []
    total_before = total_after = 0
    with core_writeback.WriteBack(
        ms, flag_backup=flag_backup, stage=stage, chunk_rows=chunk_rows
    ) as w:
        spans = list(w.chunks(chunk_rows))
        meta = {k: np.concatenate([w.read(k, s, n) for s, n in spans]) for k in names}
        rows, uniq, inverse = _flag_groups(meta, fields, scan)
        for i, (fid, ddid, sc) in enumerate(uniq):
            idx = rows[inverse == i]
            time_grid = None
            if max_rows is None or len(idx) <= max_rows:
                parts = [idx]
            else:
                time_grid = np.unique(meta["TIME"][idx])
                ubl = core_flag.unique_baselines(
                    meta["ANTENNA1"][idx], meta["ANTENNA2"][idx]
                )
                lookup = {(int(a), int(b)): k for k, (a, b) in enumerate(ubl)}
                bl = np.array(
                    [
                        lookup[(int(a), int(b))]
                        for a, b in zip(meta["ANTENNA1"][idx], meta["ANTENNA2"][idx])
                    ],
                    np.int64,
                )
                parts = [
                    idx[np.isin(bl, chosen)]
                    for chosen in core_chunks.baseline_blocks(bl, len(ubl), max_rows)
                ]
            before = after = 0
            for block in parts:
                flag = np.asarray(core_chunks.read_rows(w, "FLAG", block), bool)
                result = None
                if ahead is not None and time_grid is None:
                    result = ahead.take(i, block, flag)
                if result is None:
                    data = core_chunks.read_rows(w, column, block)
                    result = _flag_call(
                        core_flag.flag_rows,
                        data,
                        flag,
                        meta,
                        block,
                        setup,
                        strategies,
                        masks,
                        time_grid,
                    )["flags"]
                    del data
                new = flag | result
                before += int(flag.sum())
                after += int(new.sum())
                core_chunks.write_rows(w, "FLAG", block, new)
                del flag, new, result
            blocks.append(len(parts))
            total_before += before
            total_after += after
            groups.append(
                {
                    "field_id": int(fid),
                    "ddid": int(ddid),
                    "scan": int(sc),
                    "rows": len(idx),
                    "flagged_before": before / (len(idx) * cells),
                    "flagged_after": after / (len(idx) * cells),
                }
            )
    # FLAG of the selected rows in row order, read back after the write: the
    # hash of the flags written (task W3b; before, of the array in memory).
    digest = hashlib.sha256()
    step = max(1, int(chunk_rows or len(rows) or 1))
    with core_ms.open_table(ms) as t:
        for b in range(0, len(rows), step):
            for start, n in core_chunks.runs(rows[b : b + step]):
                digest.update(
                    np.ascontiguousarray(t.getcol("FLAG", start, n)).tobytes()
                )
    n_cells = len(rows) * cells
    out = {
        "column": column,
        "fields": sorted(int(f) for f in fields),
        "rows": len(rows),
        "flagged_before": total_before / n_cells if len(rows) else 0.0,
        "flagged_after": total_after / n_cells if len(rows) else 0.0,
        "groups": groups,
        "flag_sha256": digest.hexdigest(),
    }
    if max_rows is not None:
        out["chunking"] = {"max_rows": int(max_rows), "blocks": blocks}
    return out


# -- chunk tasks of the chain (research/chunk-task-api-1b.md 1.2) -------------------

SOLVERS = {"solve_one": "_solve_one", "solve_pol": "_solve_pol"}


def _jsonable(value):
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (set, frozenset)):
        return [_jsonable(v) for v in sorted(value)]
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, np.ndarray):
        return value.tolist()
    return value


def recipe(fn, ms, term, field_id, tables, common):
    """A JSON-able description of one `_solve_one` or `_solve_pol` call (`fn`
    `solve_one` or `solve_pol`) that a worker runs with the parent's code:
    the term, the field, the earlier tables by their paths (every table is
    written before the next term starts) and `common` with its
    `ChainBudget` as numbers. None when the call cannot be described so (a
    pre-applied table without a path, or a term or setting that does not
    survive JSON unchanged)."""
    import dataclasses
    import json

    used = {n: tables[n] for n in term.get("preapply", ())}
    if any(not t.get("path") for t in used.values()):
        return None
    common = dict(common)
    budget = common.pop("budget", None)
    out = {
        "fn": fn,
        "ms": str(ms),
        "term": _jsonable(term),
        "field": int(field_id),
        "tables": {
            n: {"path": str(t["path"]), "type": t["type"]} for n, t in used.items()
        },
        "common": _jsonable(common),
        "budget": None if budget is None else dataclasses.asdict(budget),
        "solve_calwt": "solve_calwt" in common,
    }
    # The worker must see what the parent sees: values that JSON changes
    # (tuples become lists, non-string keys strings) are refused here.
    if json.loads(json.dumps(out["term"])) != term or (
        json.loads(json.dumps(out["common"]))
        != {k: (sorted(v) if k == "solve_calwt" else v) for k, v in common.items()}
    ):
        return None
    return out


def from_recipe(r, read_table):
    """`(fn, ms, term, field_id, tables, common)` of a recipe; `read_table`
    reads a table from its path."""
    from . import core_chunks

    common = dict(r["common"])
    if r["solve_calwt"]:
        common["solve_calwt"] = frozenset(common["solve_calwt"])
    if r["budget"] is not None:
        common["budget"] = core_chunks.ChainBudget(**r["budget"])
    tables = {
        n: {"table": read_table(t["path"]), "type": t["type"], "path": t["path"]}
        for n, t in r["tables"].items()
    }
    fn = globals()[SOLVERS[r["fn"]]]
    return fn, Path(r["ms"]), r["term"], int(r["field"]), tables, common


def _solve_fields(fn_name, ms, term, tables, common, executor):
    """The results of `fn_name` (`solve_one` or `solve_pol`) on every field of
    `term`, in field order: here, each field's replayed solve sent to
    `executor` by chunk (`cal_chunks.Dispatch`); or, for two fields or more
    and an executor that is not inline, each field one `chain-field` task."""
    from . import cal_chunks, core_tasks

    fn = globals()[SOLVERS[fn_name]]
    fields = list(term["fields"])
    pooled = executor is not None and not executor.inline
    recipes = [
        recipe(fn_name, ms, term, f, tables, common) if pooled else None for f in fields
    ]
    if pooled and len(fields) > 1 and all(r is not None for r in recipes):
        specs = [core_tasks.chain_field_spec(r, i) for i, r in enumerate(recipes)]
        return list(executor.map(specs))
    out = []
    for f, r in zip(fields, recipes):
        d = None if r is None else cal_chunks.Dispatch(executor, r)
        with cal_chunks.dispatching(d):
            out.append(fn(ms, term, f, tables, common))
    return out


def _filled_mask(term, tables, b_filled):
    """Issue #92: `(names, mask)`, the B tables `term` pre-applies and the
    channels (bool) where any of them is interpolated, not solved
    (`rang.cal_bandpass.filled_channels`; `b_filled` the channels each B's
    `fillgaps` filled)."""
    names = [n for n in term["preapply"] if tables[n]["type"] == "B"]
    mask = None
    for n in names:
        m = cal_bandpass.filled_channels(tables[n]["table"], b_filled.get(n))
        if mask is not None and m.shape != mask.shape:
            raise ValueError(
                f"term {term['name']}: its B tables have {mask.size} and "
                f"{m.size} channels"
            )
        mask = m if mask is None else mask | m
    return names, mask


def _skip_filled_b(table, term, tables, b_filled, step):
    """Issue #92 (`skip_filled_b`, Xf and Df): flag the term's solutions in
    the channels where a B it pre-applies is interpolated, not solved
    (`_filled_mask`), and record them in `step`. Off: `table` as given."""
    if not term.get("skip_filled_b"):
        return table
    names, mask = _filled_mask(term, tables, b_filled)
    if mask is None:
        mask = np.zeros(table.flags.shape[1], bool)
    if mask.shape != (table.flags.shape[1],):
        raise ValueError(
            f"term {term['name']}: B {names[0]} has {mask.size} channels, the "
            f"solve {table.flags.shape[1]}"
        )
    table, newly = cal_pol.flag_channels(table, mask)
    step["skip_filled_b"] = {
        "b_tables": names,
        "channels": [int(c) for c in np.flatnonzero(mask)],
        "newly_flagged": newly,
    }
    return table


def _kcross_skip(term, tables, b_filled, step):
    """Issue #92 (`skip_filled_b`, KCROSS): the term with `skip_channels`
    (bool per channel) set to the channels where a B it pre-applies is
    interpolated, so they stay out of the delay fit; recorded in `step`.
    Off, or no B pre-applied: `term` as given."""
    if not term.get("skip_filled_b"):
        return term
    names, mask = _filled_mask(term, tables, b_filled)
    step["skip_filled_b"] = {
        "b_tables": names,
        "channels": [] if mask is None else [int(c) for c in np.flatnonzero(mask)],
    }
    if mask is None:
        return term
    return {**term, "skip_channels": [bool(v) for v in mask]}


def _write_filled(out_dir, name, table, filled):
    """Issue #92: B `name`'s filled mask beside its table,
    `<out_dir>/<name>.filled.json` (written only when a later term has
    `skip_filled_b` on). Returns its path."""
    import json

    mask = cal_bandpass.filled_channels(table, filled)
    path = Path(out_dir) / f"{name}.filled.json"
    doc = {
        "table": name,
        "rule": "a flagged solution of a receptor with an unflagged one in "
        "some channel (any antenna), or a channel fillgaps filled "
        "(rang.cal_bandpass.filled_channels)",
        "nchan": int(mask.size),
        "channels": [int(c) for c in np.flatnonzero(mask)],
    }
    text = json.dumps(doc, indent=1) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


# -- the secondary block beside the polarisation solves (issue #82) --------------

BLOCK_TYPES = ("K", "G", "B", "F", "A")


def concurrent(env=None):
    """False when `RANG_CAL_CONCURRENT` is `0` (or `off`, `false`, `no`)."""
    value = (os.environ if env is None else env).get("RANG_CAL_CONCURRENT", "1")
    return value.strip().lower() not in ("0", "off", "false", "no")


def concurrent_plan(terms, sf=None, executor=None, cache=None):
    """Issue #82: `{"first", "stop", "spawn", "fields"}` when `terms[first:stop]`
    (the block, CARACal's secondary section) can run in a child process
    while this one runs `terms[spawn:]`, else None.

    The terms from `stop` on are polarisation terms, `extend` steps first
    (run here before the child starts, so that every MS write of this
    process ends before it) and then solves only (which write no MS). The
    block is the terms after the last one whose table a polarisation term
    pre-applies; its K, G, B, F and A terms use only tables made before it
    or in it, and its fields are disjoint from the polarisation terms'
    fields, so that neither reads a cell the other writes. Off with
    `RANG_CAL_CONCURRENT=0`, solver flags (written as the solves go), an
    executor with workers, or without the field cache (whose held FLAG
    writes keep this process's polarisation fields' flags off the MS), and
    with `RANG_SOLVE_TRACE` (one trace file per solve, for one process only:
    research/chunk-task-api.md 1.1). On Windows too since issue #455
    (research/results/cal-concurrent-win/README.md)."""
    if not concurrent() or sf is not None or cache is None:
        return None
    if executor is not None and not executor.inline:
        return None
    if os.environ.get("RANG_SOLVE_TRACE"):
        return None
    pol = (*POLARISATION, "extend")
    stop = len(terms)
    while stop > 0 and terms[stop - 1]["type"] in pol:
        stop -= 1
    spawn = stop
    while spawn < len(terms) and terms[spawn]["type"] == "extend":
        spawn += 1
    if spawn == len(terms) or any(t["type"] == "extend" for t in terms[spawn:]):
        return None
    tail = terms[stop:]
    pos = {t["name"]: i for i, t in enumerate(terms)}
    names = {t["name"] for t in tail}
    deps = {n for t in tail for n in t.get("preapply", ()) if n not in names}
    if any(n not in pos or pos[n] >= stop for n in deps):
        return None
    first = max((pos[n] for n in deps), default=-1) + 1
    block = terms[first:stop]
    if not block or any(t["type"] not in BLOCK_TYPES for t in block):
        return None
    known = {t["name"] for t in terms[:first]}
    for t in block:
        used = set(t.get("preapply", ())) | set(t.get("tables", ()))
        if t["type"] == "F":
            used.add(t["base"])
        if not used <= known:
            return None
        known.add(t["name"])
    fields = {int(f) for t in tail for f in t["fields"]}
    if fields & {int(f) for t in block for f in t["fields"]}:
        return None
    return {"first": first, "stop": stop, "spawn": spawn, "fields": sorted(fields)}


def _spawn_block(ms, block, tables, b_filled, cache, plan, say, args):
    """Start `block` in a child process (`_Block`), after writing this
    process's held FLAG writes to the MS and filling the cache's FLAG and
    FLAG_ROW of the polarisation fields, so that this process reads no FLAG
    cell of the MS while the child writes; None (run it here) when the cache
    cannot hold them, or when the child's arguments cannot be sent to it
    (`_unshippable`, issue #455)."""
    names = ", ".join(t["name"] for t in block)
    given = {"tables": dict(tables), "b_filled": dict(b_filled)}
    why = _unshippable((str(ms), block, given, args))
    if why is not None:
        say(f"{names}: run here, not in a child process (its arguments cannot "
            f"be sent to one: {why})")  # fmt: skip
        return None
    cache.flush()
    with core_ms.open_table(ms) as t:
        held = cache.prefill(t, ("FLAG", "FLAG_ROW"), plan["fields"])
    if not held:
        say(f"{names}: run here (the field cache does not hold the flags)")
        return None
    say(f"{names}: in a child process beside the polarisation solves (issue #82)")
    return _Block(ms, block, given, args, say)


@contextlib.contextmanager
def _bare_main():
    """Issue #455: an empty `__main__` while a spawned child starts, so that
    multiprocessing's spawn neither runs the caller's script again in the
    child (`init_main_from_path`) nor imports its `-m` module
    (`init_main_from_name`). A script that calls `run` without an
    `if __name__ == "__main__":` guard would otherwise repeat its own work,
    `run` included, in the child, beside this process's writes to the same
    MS and tables. The child needs nothing from `__main__`: `_block_main`
    and its arguments come from rang (`_unshippable` checks that). Restored
    when the start returns; spawn writes its preparation data and the
    process object before `Process.start` returns, on Windows and POSIX."""
    import sys
    import types

    main = sys.modules.get("__main__")
    sys.modules["__main__"] = types.ModuleType("__main__")
    try:
        yield
    finally:
        if main is None:
            del sys.modules["__main__"]
        else:
            sys.modules["__main__"] = main


def _unshippable(payload):
    """Issue #455: None when `payload` pickles with an empty `__main__`
    (`_bare_main`), as the spawned child receives it; else why not (an
    object defined in the caller's script, a lambda or a local class, an
    open handle), and the block runs in this process instead."""
    import pickle

    with _bare_main():
        try:
            pickle.dumps(payload)
        except Exception as error:  # noqa: BLE001 - any pickling failure
            return f"{type(error).__name__}: {error}"
    return None


class _Block:
    """A block of terms run by `run` in a spawned child process: its log
    lines reach `say` as they come; `wait()` returns its `run` result (the
    block's tables and steps) and counts its FLAG writes in this process."""

    def __init__(self, ms, terms, given, args, say):
        import multiprocessing
        import threading

        ctx = multiprocessing.get_context("spawn")
        self._say = say
        self._queue = ctx.Queue()
        self._proc = ctx.Process(
            target=_block_main,
            args=(str(ms), terms, given, args, self._queue, core_malloc.inherit()),
            name="rang-calibrate-block",
        )
        with _bare_main():  # issue #455: the caller's script is not run again
            self._proc.start()
        self._end = None
        self._thread = threading.Thread(target=self._drain, daemon=True)
        self._thread.start()

    def _drain(self):
        import queue

        while True:
            try:
                message = self._queue.get(timeout=2.0)
            except queue.Empty:
                if self._proc.is_alive():
                    continue
                try:  # what it put before it exited
                    message = self._queue.get(timeout=10.0)
                except queue.Empty:
                    code = self._proc.exitcode
                    self._end = ("error", RuntimeError(
                        f"calibrate: the secondary block's process ended (exit code "
                        f"{code}) without a result"
                    ))  # fmt: skip
                    return
            if message[0] == "log":
                self._say(message[1])
                continue
            self._end = message
            return

    def wait(self, raise_error=True):
        """The child's result, once it has ended (it writes the MS, so it
        is never killed); its error is raised (or, with `raise_error`
        False, dropped: an error here is already on its way)."""
        self._thread.join()
        self._proc.join()
        kind, *rest = self._end
        if kind == "done":
            result, flag_writes = rest
            core_writeback.add_flag_writes(flag_writes)
            return result
        if raise_error:
            raise rest[0]
        return None


def _block_main(ms, terms, given, args, queue, malloc=None):
    """The child process of `_Block`: `run` on `terms` with the earlier
    tables `given`; puts `("log", text)` lines, then `("done", result, FLAG
    writes)` (the block's own tables) or `("error", exception)`. With
    `malloc` (`core_malloc.inherit()` of the parent), glibc's malloc
    settings of the parent first, its watchdog on the same tree and limit
    (issue #523)."""
    try:
        if malloc is not None:
            core_malloc.tune(**malloc)
        before = core_writeback.flag_writes()
        out = run(
            ms, terms, log=lambda text: queue.put(("log", text)), _given=given, **args
        )
        names = {t["name"] for t in terms}
        out["tables"] = {n: v for n, v in out["tables"].items() if n in names}
        queue.put(("done", out, core_writeback.flag_writes() - before))
    except BaseException as error:  # noqa: BLE001 - handed to the parent
        import pickle
        import traceback

        text = traceback.format_exc()
        try:
            pickle.dumps(error)
        except Exception:  # noqa: BLE001
            error = RuntimeError(text)
        queue.put(("log", f"secondary block failed:\n{text}"))
        queue.put(("error", error))


def run(
    ms,
    terms,
    *,
    out_dir,
    model_column="MODEL_DATA",
    weight_column="WEIGHT_SPECTRUM",
    scan=None,
    masks=None,
    chunk_rows=None,
    flag_backup=core_writeback.DEFAULT_BACKUP,
    stage="calibrate",
    log=None,
    budget=None,
    average_time=False,
    average_freq=False,
    casa_phase_weights=False,
    phase_least_squares=False,
    bandpass_model_divided=False,
    k_zero_start=False,
    k_error="diagonal",
    xf_calwt=False,
    solve_calwt=(),
    executor=None,
    solver_flags=None,
    _given=None,
):
    """Run `terms` in order on `ms`, writing each table to `out_dir/<name>`.

    Every term is a dict with `type` (K, G, B, F or A), `name`, `fields`
    (MS field ids) and, for K, G, B and F: `solint`, `combine`, `refant`,
    `refantmode`, `minsnr`, `minblperant`, `uvrange`, `preapply` (names of
    earlier terms), `interp` (one per pre-applied table, or empty for
    linear), `max_iterations`, `stop_criterion`, `stop_fraction` and
    `model` (`"column"`: `model_column`; `"unit"`: CASA's `smodel=[1,0,0,0]`),
    and optionally `scan` and `timerange` (issue #74, CASA strings,
    `rang.cal_select`: the rows the term solves on, within `scan`);
    G and F `calmode`; B `fillgaps`; K optionally `kind`; F `base` (the G
    table copied, CARACal's primary G) and `smodel`. A has `tables` (names,
    see `a_tables`), `gainfield` (one per table), `strategies` (parsed
    Tricolour steps) and optionally `interp` (one CASA interp string for
    every table, default `linear`; issue #446; `rang-core calibrate` gives
    an A term without one the section's own mode,
    `core_pipeline.section_interp`, issue #493) and `interp_from`
    (recorded in the step). Gpol, KCROSS, Xf and Df (task C6w, `rang.cal_pol`,
    research/c6w-polwire.md) have the K, G, B keys (KCROSS and Xf ignore
    `refant`, Xf `minsnr` and `minblperant`) and `parang`, `frame`,
    `receptor_angle` and optionally `model_column` (overrides
    `model_column`); KCROSS `estimator`; Df `clip` (an amplitude, or None)
    and `min_data_fraction`; Xf, Df and KCROSS `skip_filled_b` (issue #92:
    Xf's and Df's solutions flagged in the channels where a pre-applied B is
    interpolated, `_skip_filled_b`; KCROSS fits without those channels,
    `_kcross_skip`; recorded in the step, and each such B writes
    `<name>.filled.json` beside its table). An `extend` term (task E0, `rang.flag_extend`)
    has `fields` and optionally `settings`. `weight_column` (None for unit weights) and `scan`
    reach every solve and A step. Every MS write goes through
    `core_writeback.WriteBack` with `flag_backup` (saved once, before the
    first write). `budget` (task W3b, research/w3b-chainchunks.md): a
    `core_chunks.Budget`; every solve then reads its field in chunks of
    whole solution intervals and every A step flags in blocks of baselines
    within it, with the result of the one-call run. `average_time` (task
    E2, `calibrate.average_time`): every K, G, B, F, Gpol, KCROSS, Xf and
    Df solve is on its data and model averaged in time within each solution
    interval (CASA's pre-averaging, `rang.cal_chunks.load_averaged`); the A
    steps are unchanged. `average_freq` (task E2, `calibrate.average_freq`):
    every G, F and Gpol solve is on its data and model averaged over the
    window's channels (`rang.cal_gain.frequency_averaged`, CASA's G-type
    estimator); K, B, KCROSS, Xf and Df are unchanged.
    `casa_phase_weights` (task A3, `calibrate.casa_phase_weights`, needs
    `average_freq`): every calmode `p` G and Gpol solve uses CASA's
    phase-only datum (`rang.cal_gain.gaincal`). `bandpass_model_divided`
    (task e2a-3b-diag, `calibrate.bandpass_model_divided`,
    research/e2a-3b-diag.md): every B solve divides the pre-applied data by
    the (corrupted) model before any average (`rang.cal_bandpass.bandpass`
    `model_divided`). `k_zero_start` (`calibrate.k_zero_start`,
    research/calchain-floor.md section 12): every K solve also runs from a
    zero start and keeps, per interval, the run with the lower residual
    (`rang.cal_delay.solve` `zero_start`). `k_error` (`calibrate.k_error`,
    issue #101): `"sandwich"` gives every `delay_and_offset` K solve the
    delay errors of the whole interval's Hessian and the residuals'
    sandwich (`rang.cal_delay.solve` `k_error`). `xf_calwt` (`calibrate.xf_calwt`,
    research/xf-gap.md section 7): every Xf solve weights its cells as
    CASA's `calwt` scales them by the pre-applied tables
    (`rang.cal_pol.load`'s `calwt`). `solve_calwt` (task calwt-terms,
    research/calwt-terms.md; `calibrate.k_calwt`, `g_calwt`, `gpol_calwt`,
    `kcross_calwt`, `df_calwt`): the solve types of `CALWT_TYPES` whose
    weights are scaled by CASA's `calwt` factor of the tables that correct
    their data (`rang.cal_gain.calwt_factor`; F is not). `executor` (a
    `rang.core_tasks.Executor`; default inline): the K, G, B and
    polarisation solves go through it by chunk or by field
    (research/chunk-task-api-1b.md 1.2), with the same tables.
    `solver_flags` (issue #58, `calibrate.solver_flags`, research/solver-flags.md):
    when its mode is not off, every G and B solve of the types in its
    `terms` runs flag passes on its residual and re-solves
    (`rang.solver_flags.rounds`), the flags OR-ed into FLAG as the solve
    goes; each solution record carries the passes.

    Issue #82: when `concurrent_plan` finds the polarisation terms
    independent of a block of terms before them (CARACal's secondary
    section), that block runs in a child process (`_spawn_block`) while
    this one solves the polarisation terms, with the same tables, steps (in
    term order) and MS bytes. `_given` (the child's): the tables and B
    fills of the terms before the block. Returns
    `{"tables": {name: {...}}, "steps": [...]}`."""
    ms = Path(ms)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    say = log or (lambda text: None)
    tables, steps = {}, []
    b_filled = {}  # issue #92: per B, the channels its fillgaps filled
    # Issue #92: the B tables a `skip_filled_b` term pre-applies write their
    # filled mask beside them; none when the option is off everywhere.
    skip_bs = {
        n for t in terms if t.get("skip_filled_b") for n in t.get("preapply", ())
    }
    if _given is not None:
        tables.update(_given["tables"])
        b_filled.update(_given["b_filled"])
    # The arguments a child running a block of the terms gets (issue #82).
    block_args = {
        "out_dir": out_dir,
        "model_column": model_column,
        "weight_column": weight_column,
        "scan": scan,
        "masks": masks,
        "chunk_rows": chunk_rows,
        "flag_backup": flag_backup,
        "stage": stage,
        "budget": budget,
        "average_time": average_time,
        "average_freq": average_freq,
        "casa_phase_weights": casa_phase_weights,
        "phase_least_squares": phase_least_squares,
        "bandpass_model_divided": bandpass_model_divided,
        "k_zero_start": k_zero_start,
        **({"k_error": k_error} if k_error != "diagonal" else {}),
        "xf_calwt": xf_calwt,
        "solve_calwt": tuple(sorted(solve_calwt)),
    }
    common = {"model_column": model_column, "weight_column": weight_column}
    if scan is not None:
        common["scan"] = [int(s) for s in np.atleast_1d(scan)]
    if budget is not None:
        common["budget"] = budget.chain()
    if average_time:
        common["average_time"] = True
    if average_freq:
        common["average_freq"] = True
    if casa_phase_weights and phase_least_squares:
        raise ValueError(
            "casa_phase_weights and phase_least_squares exclude each other"
        )
    if casa_phase_weights or phase_least_squares:
        if not average_freq:
            raise ValueError(
                ("phase_least_squares" if phase_least_squares else "casa_phase_weights")
                + " needs average_freq"
            )
        # Issue #428: the least-squares datum is the CASA datum with weight
        # |X| (`cal_gain.phase_only` power 1).
        common["casa_phase_weights"] = (
            cal_gain.LEAST_SQUARES if phase_least_squares else True
        )
    if bandpass_model_divided:
        common["model_divided"] = True
    if k_zero_start:
        common["zero_start"] = True
    if k_error != "diagonal":
        common["k_error"] = k_error  # issue #101
    if xf_calwt:
        common["xf_calwt"] = True
    solve_calwt = frozenset(solve_calwt)
    if solve_calwt - CALWT_TYPES:
        raise ValueError(f"solve_calwt takes {sorted(CALWT_TYPES)}")
    if solve_calwt:
        common["solve_calwt"] = solve_calwt
    sf = None
    if solver_flags is not None and solver_flags.get("mode", "off") != "off":
        from . import solver_flags as _sf

        if executor is not None and not executor.inline:
            raise ValueError("solver_flags: data.processes 1 only")
        sf = {
            "cfg": dict(solver_flags),
            "write": _sf.or_writer(
                ms, flag_backup=flag_backup, stage=stage, chunk_rows=chunk_rows
            ),
        }
    with _field_cache(ms, terms, common, executor) as cache:

        def one(term):
            kind, name = term["type"], term["name"]
            say(f"{kind} {name} on fields {term['fields']}")
            step = {"type": kind, "name": name, "fields": list(term["fields"])}
            with _profiled(step, say):
                for key in ("scan", "timerange"):  # issue #74: only when given
                    if term.get(key) is not None:
                        step[key] = term[key]
                if kind in ("K", "G", "B"):
                    made, records = [], []
                    use = common
                    if sf is not None and _sf.selects(sf["cfg"]["terms"], kind, name):
                        use = {**common, "solver_flags": sf}
                    solved = _solve_fields("solve_one", ms, term, tables, use, executor)
                    for f, (table, sol, info) in zip(term["fields"], solved):
                        made.append(table)
                        records.append(_solution_record(sol, info, f))
                    if kind == "B":
                        b_filled[name] = np.any(
                            [s.filled.any(axis=(0, 2, 3)) for _, s, _ in solved], 0
                        )
                    table = (
                        cal_fluxscale.append(made[0], *made[1:])
                        if len(made) > 1
                        else made[0]
                    )
                    step["solutions"] = records
                    _note_step(
                        step, [r.get(cal_gain.NONFINITE, 0) for r in records], say
                    )
                elif kind == "F":
                    base = copy.deepcopy(tables[term["base"]]["table"])
                    kwargs = dict(common)
                    kwargs.update(
                        solint=term["solint"],
                        combine=term["combine"],
                        calmode=term["calmode"],
                        refant=term["refant"],
                        refantmode=term["refantmode"],
                        minsnr=term["minsnr"],
                        minblperant=term["minblperant"],
                        uvrange=term["uvrange"],
                        gaintable=[tables[n]["table"] for n in term["preapply"]] or (),
                        interp=list(term["interp"]) or "linear",
                        max_iterations=term["max_iterations"],
                        stop_criterion=term["stop_criterion"],
                        stop_fraction=term["stop_fraction"],
                    )
                    sel = cal_select.for_term(common.get("scan"), term)
                    if sel is not None:
                        kwargs["scan"] = sel  # issue #74
                    kwargs.pop("model_column")
                    kwargs.pop("model_divided", None)  # task e2a-3b-diag: B solves only
                    kwargs.pop("zero_start", None)  # calchain-floor: K solves only
                    kwargs.pop("k_error", None)  # issue #101: K solves only
                    kwargs.pop("xf_calwt", None)  # task xf-gap: Xf solves only
                    kwargs.pop("solve_calwt", None)  # task calwt-terms: not F
                    table, record, merged = cal_fluxscale.bootstrap(
                        ms,
                        base,
                        term["fields"],
                        smodel=tuple(term.get("smodel") or cal_fluxscale.SMODEL_UNIT),
                        **kwargs,
                    )
                    caltable.write(merged, out_dir / f"{name}.append")
                    step["base"] = term["base"]
                    step["fluxscale"] = cal_fluxscale.summary(record)
                    _note_step(step, [record["rang"].get(cal_gain.NONFINITE, 0)], say)
                    step["append_table"] = str(out_dir / f"{name}.append")
                elif kind == "A":
                    names = list(term["tables"])
                    applied = [tables[n]["table"] for n in names]
                    kinds = [tables[n]["type"] for n in names]
                    mode = term.get("interp") or "linear"  # issue #446
                    max_rows = None if budget is None else budget.rows("flag")
                    # Issue #521: the flagger runs on the corrected rows as
                    # applycal's chunks come, beside its reads and writes.
                    ahead = None
                    if flag_ahead():
                        ahead = FlagAhead(
                            ms,
                            term["fields"],
                            term["strategies"],
                            masks=masks,
                            scan=common.get("scan"),
                            chunk_rows=chunk_rows,
                            max_rows=max_rows,
                        )
                        if not ahead.enabled:
                            ahead.close()
                            ahead = None
                    try:
                        summary = applycal.applycal(
                            ms,
                            applied,
                            interp=[mode] * len(applied),
                            gainfield=list(term["gainfield"]),
                            calwt=[False],
                            field=list(term["fields"]),
                            applymode="calflag",
                            column="CORRECTED_DATA",
                            chunk_rows=chunk_rows,
                            # with `ahead`, the chunk that fits beside a
                            # group in the flagger
                            pass_rows=None if ahead is None else ahead.chunk_rows,
                            flag_backup=flag_backup,
                            stage=stage,
                            scan=common.get("scan"),
                            tap=None if ahead is None else ahead.tap,
                        )
                        flagged = flag_corrected(
                            ms,
                            term["fields"],
                            term["strategies"],
                            masks=masks,
                            scan=common.get("scan"),
                            chunk_rows=chunk_rows,
                            flag_backup=flag_backup,
                            stage=stage,
                            max_rows=max_rows,
                            ahead=ahead,
                        )
                    finally:
                        if ahead is not None:
                            ahead.close()
                    step.update(
                        tables=names,
                        gainfield=list(term["gainfield"]),
                        applied=summary,
                        flagged=flagged,
                    )
                    if term.get("interp"):
                        step["interp"] = mode
                    if term.get("interp_from"):  # issue #493: the section's mode
                        step["interp_from"] = term["interp_from"]
                    if k_alone(kinds):
                        step["warning"] = K_ALONE
                    steps.append(step)
                    return
                elif kind == "extend":
                    # Task E0: CARACal's flagdata mode=extend (rang.flag_extend).
                    from . import flag_extend

                    step["extended"] = flag_extend.extend_ms(
                        ms,
                        term["fields"],
                        scans=common.get("scan"),
                        settings=term.get("settings"),
                        chunk_rows=chunk_rows,
                        flag_backup=flag_backup,
                        stage=stage,
                    )
                    steps.append(step)
                    return
                elif kind in POLARISATION:
                    made, records = [], []
                    if kind == "KCROSS":
                        term = _kcross_skip(term, tables, b_filled, step)
                    solved = _solve_fields(
                        "solve_pol", ms, term, tables, common, executor
                    )
                    for table, record in solved:
                        made.append(table)
                        records.append(record)
                    table = (
                        cal_fluxscale.append(made[0], *made[1:])
                        if len(made) > 1
                        else made[0]
                    )
                    step["solutions"] = records
                    _note_step(
                        step, [r.get(cal_gain.NONFINITE, 0) for r in records], say
                    )
                    step["frame"] = term.get("frame", "casa")
                    if kind == "Df" and term.get("clip") is not None:
                        table, clipped = cal_pol.clip_df(table, term["clip"])
                        step["clip"] = term["clip"]
                        step["clipped"] = clipped
                    if kind in ("Xf", "Df"):  # KCROSS's is in its fit
                        table = _skip_filled_b(table, term, tables, b_filled, step)
                else:
                    raise ValueError(
                        f"term {name}: type {kind} is not run by cal_chain.run"
                    )
                path = out_dir / name
                caltable.write(table, path)
                tables[name] = {
                    "table": table,
                    "type": kind,
                    "fields": list(term["fields"]),
                    "path": str(path),
                }
                step.update(
                    path=str(path),
                    table_sha256=_sha(table),
                    rows=len(table.main["TIME"]),
                )
                if kind == "B" and name in skip_bs:
                    step["filled_mask"] = str(
                        _write_filled(out_dir, name, table, b_filled.get(name))
                    )
                steps.append(step)

        # Issue #82: the secondary block in a child process while this one
        # solves the polarisation terms, when they are independent.
        plan = (
            None if _given is not None else concurrent_plan(terms, sf, executor, cache)
        )
        block, at = None, None
        with contextlib.ExitStack() as pinned:
            try:
                for idx, term in enumerate(terms):
                    if plan is not None and idx == plan["first"]:
                        at = len(steps)
                    if plan is not None and plan["first"] <= idx < plan["stop"]:
                        continue
                    if plan is not None and idx == plan["spawn"]:
                        # Row counts pinned before the child can write.
                        pinned.enter_context(core_ms.known_rows(ms))
                        block = _spawn_block(
                            ms, terms[plan["first"] : plan["stop"]], tables, b_filled,
                            cache, plan, say, block_args,
                        )  # fmt: skip
                        if block is None:  # serially, here, in term order
                            pinned.close()
                            n = len(steps)
                            for t in terms[plan["first"] : plan["stop"]]:
                                one(t)
                            moved = steps[n:]
                            del steps[n:]
                            steps[at:at] = moved
                    one(term)
            except BaseException:
                if block is not None:
                    block.wait(raise_error=False)
                raise
            if block is not None:
                child = block.wait()
                steps[at:at] = child["steps"]
                tables.update(child["tables"])
    if plan is not None:
        made = dict(tables)
        tables = {t["name"]: made[t["name"]] for t in terms if t["name"] in made}
    return {"tables": tables, "steps": steps}


__all__ = [
    "K_ALONE",
    "POLARISATION",
    "SOLVED",
    "FlagAhead",
    "a_tables",
    "flag_ahead",
    "flag_corrected",
    "k_alone",
    "primary",
    "run",
]
