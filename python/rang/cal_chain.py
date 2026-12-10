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
    core_chunks,
    core_flag,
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
        "weight_column": common["weight_column"],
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
        kwargs["casa_phase_weights"] = True  # task A3: calmode p only
    if kind == "Xf" and common.get("xf_calwt"):
        kwargs["calwt"] = True  # task xf-gap: CASA's calwt solve weights
    if kind in common.get("solve_calwt", ()):
        kwargs["solve_calwt"] = True  # task calwt-terms: Gpol, KCROSS, Df
    if term["model"] == "unit":
        nrow, nchan = _rows_of(ms, field_id, sel)
        kwargs["model"] = cal_fluxscale.smodel_view(nrow, nchan)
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
            **kwargs,
        )
        record.update(
            rows=len(ld.rows),
            intervals=len(ld.keys),
            delay_ns=[float(v) for v in sol.delay_ns],
            err_ns=[float(v) for v in sol.err_ns],
            estimator=sol.settings["estimator"],
        )
        return table, record
    if kind == "Xf":
        table, sol, ld = cal_pol.xf(ms, **kwargs)
        record.update(
            rows=len(ld.rows),
            intervals=len(ld.keys),
            flagged_fraction=float((~sol.ok).mean()),
        )
        return table, record
    if kind == "Df":
        table, sol, ld = cal_pol.df(
            ms,
            refant=term["refant"],
            minsnr=term["minsnr"],
            minblperant=term["minblperant"],
            min_data_fraction=term.get("min_data_fraction"),
            **kwargs,
        )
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
    if "zero_start_intervals" in settings:  # research/k-ambiguity.md
        out["zero_start_intervals"] = [int(i) for i in settings["zero_start_intervals"]]
    if settings.get("half_period_delays"):  # research/k-ambiguity.md
        out["half_period_delays"] = settings["half_period_delays"]
    return out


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
):
    """C1's O1: the Tricolour port (`core_flag.flag_rows`) on `column` of the
    rows of `fields` (and `scan`), per field, data description and scan as
    Tricolour groups them; the result OR'd into FLAG. Returns a summary.
    `max_rows` (task W3b, research/w3b-chainchunks.md): a group with more
    rows is flagged in blocks of consecutive baselines on the group's time
    grid, as `rang-core flag` (task W3), with the same flags."""
    ms = Path(ms)
    lay = core_writeback.layout(ms)
    with core_ms.open_table(ms / "ANTENNA") as t:
        positions = np.asarray(t.getcol("POSITION"), np.float64)
    with core_ms.open_table(ms / "SPECTRAL_WINDOW") as t:
        chan_freq = np.asarray(t.getcol("CHAN_FREQ", 0, 1)[0], np.float64)
        chan_width = np.asarray(t.getcol("CHAN_WIDTH", 0, 1)[0], np.float64)
    corr = np.asarray(lay["corr_type"], np.int32)
    cells = int(np.prod(lay["cell"]))
    names = ("FIELD_ID", "DATA_DESC_ID", "SCAN_NUMBER", "ANTENNA1", "ANTENNA2", "TIME")
    groups, blocks = [], []
    total_before = total_after = 0
    with core_writeback.WriteBack(
        ms, flag_backup=flag_backup, stage=stage, chunk_rows=chunk_rows
    ) as w:
        spans = list(w.chunks(chunk_rows))
        meta = {k: np.concatenate([w.read(k, s, n) for s, n in spans]) for k in names}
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
        inverse = np.asarray(inverse).reshape(-1)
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
                data = core_chunks.read_rows(w, column, block)
                flag = np.asarray(core_chunks.read_rows(w, "FLAG", block), bool)
                result = core_flag.flag_rows(
                    data,
                    flag,
                    meta["ANTENNA1"][block],
                    meta["ANTENNA2"][block],
                    meta["TIME"][block],
                    positions,
                    chan_freq,
                    chan_width,
                    corr,
                    strategies,
                    masks=masks,
                    want_intensity=False,
                    want_stages=False,
                    time_grid=time_grid,
                )
                del data
                new = flag | result["flags"]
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


def _skip_filled_b(table, term, tables, b_filled, step):
    """Issue #92 (`skip_filled_b`, Xf and Df): flag the term's solutions in
    the channels where a B it pre-applies is interpolated, not solved
    (`rang.cal_bandpass.filled_channels`; `b_filled` the channels each B's
    `fillgaps` filled), and record them in `step`. Off: `table` as given."""
    if not term.get("skip_filled_b"):
        return table
    names = [n for n in term["preapply"] if tables[n]["type"] == "B"]
    mask = np.zeros(table.flags.shape[1], bool)
    for n in names:
        m = cal_bandpass.filled_channels(tables[n]["table"], b_filled.get(n))
        if m.shape != mask.shape:
            raise ValueError(
                f"term {term['name']}: B {n} has {m.size} channels, the solve "
                f"{mask.size}"
            )
        mask |= m
    table, newly = cal_pol.flag_channels(table, mask)
    step["skip_filled_b"] = {
        "b_tables": names,
        "channels": [int(c) for c in np.flatnonzero(mask)],
        "newly_flagged": newly,
    }
    return table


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
    on Windows (serial there: a writer's rename of `table.dat` may meet a
    reader's open handle), and with `RANG_SOLVE_TRACE` (one trace file per
    solve, for one process only: research/chunk-task-api.md 1.1)."""
    if not concurrent() or sf is not None or cache is None or os.name == "nt":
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


# Issue #456: CPU seconds per 1,000 MS rows of a term's fields, by term type,
# from dev-cal's serial profile (research/results/cal-concurrent, prof
# dev-cal-base-p2: 1,024 channels, 4 correlations; K, B from the primary
# section, G from Gsec). `concurrent_split`'s "cost" share weighs the block
# against the polarisation solves with them.
TERM_COST = {
    "K": 0.421,
    "G": 0.607,
    "B": 0.459,
    "F": 0.516,
    "A": 10.095,
    "Gpol": 1.116,
    "KCROSS": 0.592,
    "Xf": 0.632,
    "Df": 0.754,
}
SPLITS = ("cost", "half")


def split_mode(env=None):
    """`RANG_CAL_CONCURRENT_SPLIT`: "cost" (the default), "half", or the
    child's share as a number in (0, 1)."""
    value = (os.environ if env is None else env).get("RANG_CAL_CONCURRENT_SPLIT", "")
    value = value.strip().lower() or "cost"
    if value in SPLITS:
        return value
    try:
        share = float(value)
    except ValueError:
        share = -1.0
    if not 0.0 < share < 1.0:
        raise ValueError(
            f"RANG_CAL_CONCURRENT_SPLIT {value!r}: cost, half or a number in (0, 1)"
        )
    return share


def _field_rows(ms, scan):
    """{field id: MS rows} within `scan`."""
    with core_ms.open_table(ms) as t:
        field = np.asarray(t.getcol("FIELD_ID"))
        if scan is not None:
            field = field[np.isin(np.asarray(t.getcol("SCAN_NUMBER")), scan)]
    ids, counts = np.unique(field, return_counts=True)
    return {int(i): int(n) for i, n in zip(ids, counts)}


def concurrent_split(block, tail, threads, budget, rows, mode=None):
    """Issue #456: how the parent (`tail`, the polarisation solves) and the
    child (`block`) share `threads` rayon threads and `budget`'s memory
    limit while both run. "half": half each; "cost": the block's share of
    the two sides' `TERM_COST` x rows (`rows`: {field: MS rows}); a number:
    the child's share. Returns `{"mode", "share", "threads": (parent,
    child), "budget": (parent, child)}` (budgets None without `budget`), or
    a string saying why the two cannot share them (then the stage runs
    serially): fewer than 2 threads, or a share in which a solve's field
    does not fit."""
    mode = split_mode() if mode is None else mode
    if mode == "half":
        share = 0.5
    elif mode == "cost":

        def cost(terms):
            return sum(
                TERM_COST.get(t["type"], 0.0)
                * sum(rows.get(int(f), 0) for f in t["fields"])
                for t in terms
            )

        whole = cost(block) + cost(tail)
        share = cost(block) / whole if whole > 0 else 0.5
    else:
        share = float(mode)
    threads = int(threads)
    if threads < 2:
        return f"{threads} thread: nothing to share"
    child = min(threads - 1, max(1, round(threads * share)))
    out = {"mode": mode, "share": share, "threads": (threads - child, child)}
    if budget is None:
        out["budget"] = (None, None)
        return out
    budgets = (budget.shared(1.0 - share), budget.shared(share))
    for side, terms, b in (("parent", tail, budgets[0]), ("child", block, budgets[1])):
        try:
            chain = b.chain()
            if any(t["type"] == "A" for t in terms):
                b.rows("apply")
        except core_chunks.MemoryLimitError as exc:
            return f"the {side}'s memory share: {exc}"
        for t in terms:
            if t["type"] not in (*SOLVED, *POLARISATION):
                continue
            per_channel = t["type"] in ("B", "Xf", "Df")
            for f in t["fields"]:
                n = rows.get(int(f), 0)
                _, _, block_rows = chain.plan(n, *budget.cell, per_channel)
                if block_rows < 1:
                    return (
                        f"the {side}'s memory share ({b.limit_text} GiB) does not "
                        f"hold {t['name']}'s field {f} ({n} rows)"
                    )
    out["budget"] = budgets
    return out


def _spawn_block(ms, block, tail, tables, b_filled, cache, plan, say, args):
    """Start `block` in a child process (`_Block`), after writing this
    process's held FLAG writes to the MS and filling the cache's FLAG and
    FLAG_ROW of the polarisation fields, so that this process reads no FLAG
    cell of the MS while the child writes; `(block, split)`, or None (run it
    here) when the cache cannot hold them or the two processes cannot share
    the threads and memory (`concurrent_split`, issue #456)."""
    from . import core

    names = ", ".join(t["name"] for t in block)
    split = concurrent_split(
        block,
        tail,
        core.extension().kernel_pool_threads(),
        args["budget"],
        _field_rows(ms, args["scan"]),
    )
    if isinstance(split, str):
        say(f"{names}: run here ({split}; issue #456)")
        return None
    cache.flush()
    with core_ms.open_table(ms) as t:
        held = cache.prefill(t, ("FLAG", "FLAG_ROW"), plan["fields"])
    if not held:
        say(f"{names}: run here (the field cache does not hold the flags)")
        return None
    parent, child = split["threads"]
    say(
        f"{names}: in a child process beside the polarisation solves (issue #82); "
        f"split {split['mode']} (issue #456): child share {split['share']:.3f}, "
        f"threads {parent} here and {child} there"
    )
    given = {
        "tables": dict(tables),
        "b_filled": dict(b_filled),
        "threads": child,
        "share": split["share"],
    }
    return _Block(ms, block, given, args, say), split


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
            args=(str(ms), terms, given, args, self._queue),
            name="rang-calibrate-block",
        )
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

    @property
    def running(self):
        """True until the child has handed back its result or ended."""
        return self._end is None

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


def _share(common, whole, split):
    """Issue #456: cap this process's calibration kernels at the parent's
    threads of `split`, and plan its solves under its memory share; with
    `split` None, lift both."""
    from . import core

    if split is None:
        _share_back(common, whole)
        return
    core.extension().kernel_threads(split["threads"][0])
    if split["budget"][0] is not None:
        common["budget"] = split["budget"][0].chain()


def _share_back(common, whole):
    from . import core

    core.extension().kernel_threads(0)
    if whole is not None:
        common["budget"] = whole


def _block_main(ms, terms, given, args, queue):
    """The child process of `_Block`: `run` on `terms` with the earlier
    tables `given`; puts `("log", text)` lines, then `("done", result, FLAG
    writes)` (the block's own tables) or `("error", exception)`."""
    # Issue #456: the child's share of the threads, before its rayon pool is
    # built (at the first kernel; nothing has run one in this process yet).
    os.environ["RAYON_NUM_THREADS"] = str(int(given["threads"]))
    try:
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
    bandpass_model_divided=False,
    k_zero_start=False,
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
    every table, default `linear`; issue #446). Gpol, KCROSS, Xf and Df (task C6w, `rang.cal_pol`,
    research/c6w-polwire.md) have the K, G, B keys (KCROSS and Xf ignore
    `refant`, Xf `minsnr` and `minblperant`) and `parang`, `frame`,
    `receptor_angle` and optionally `model_column` (overrides
    `model_column`); KCROSS `estimator`; Df `clip` (an amplitude, or None)
    and `min_data_fraction`; Xf and Df `skip_filled_b` (issue #92: their
    solutions flagged in the channels where a pre-applied B is interpolated,
    `_skip_filled_b`, recorded in the step). An `extend` term (task E0, `rang.flag_extend`)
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
    (`rang.cal_delay.solve` `zero_start`). `xf_calwt` (`calibrate.xf_calwt`,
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
    term order) and MS bytes. Issue #456: while both run they share the
    rayon threads and `budget`'s limit (`concurrent_split`): the child's
    pool and this process's calibration kernels (`rang._core.kernel_threads`)
    take their shares of the threads, and each plans its solves and apply
    chunks under its share of the memory; the A steps' flag blocks keep the
    whole limit's `max_rows`. `_given` (the child's): the tables and B
    fills of the terms before the block, its threads and memory share. Returns
    `{"tables": {name: {...}}, "steps": [...]}`."""
    ms = Path(ms)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    say = log or (lambda text: None)
    tables, steps = {}, []
    b_filled = {}  # issue #92: per B, the channels its fillgaps filled
    if _given is not None:
        tables.update(_given["tables"])
        b_filled.update(_given["b_filled"])
    # Issue #456: a child plans its solves and apply chunks under its share of
    # the memory limit; its A steps' flag blocks keep the whole limit's
    # (`flag_corrected`'s `max_rows`, which its step records).
    shared = budget
    if _given is not None and budget is not None and _given.get("share") is not None:
        shared = budget.shared(_given["share"])
        if chunk_rows is not None:
            chunk_rows = min(int(chunk_rows), shared.rows("apply"))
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
        "bandpass_model_divided": bandpass_model_divided,
        "k_zero_start": k_zero_start,
        "xf_calwt": xf_calwt,
        "solve_calwt": tuple(sorted(solve_calwt)),
    }
    common = {"model_column": model_column, "weight_column": weight_column}
    if scan is not None:
        common["scan"] = [int(s) for s in np.atleast_1d(scan)]
    if budget is not None:
        common["budget"] = shared.chain()
    if average_time:
        common["average_time"] = True
    if average_freq:
        common["average_freq"] = True
    if casa_phase_weights:
        if not average_freq:
            raise ValueError("casa_phase_weights needs average_freq")
        common["casa_phase_weights"] = True
    if bandpass_model_divided:
        common["model_divided"] = True
    if k_zero_start:
        common["zero_start"] = True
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
                    step["append_table"] = str(out_dir / f"{name}.append")
                elif kind == "A":
                    names = list(term["tables"])
                    applied = [tables[n]["table"] for n in names]
                    kinds = [tables[n]["type"] for n in names]
                    mode = term.get("interp") or "linear"  # issue #446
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
                        flag_backup=flag_backup,
                        stage=stage,
                        scan=common.get("scan"),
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
                        max_rows=None if budget is None else budget.rows("flag"),
                    )
                    step.update(
                        tables=names,
                        gainfield=list(term["gainfield"]),
                        applied=summary,
                        flagged=flagged,
                    )
                    if term.get("interp"):
                        step["interp"] = mode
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
                    step["frame"] = term.get("frame", "casa")
                    if kind == "Df" and term.get("clip") is not None:
                        table, clipped = cal_pol.clip_df(table, term["clip"])
                        step["clip"] = term["clip"]
                        step["clipped"] = clipped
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
                steps.append(step)

        # Issue #82: the secondary block in a child process while this one
        # solves the polarisation terms, when they are independent.
        plan = (
            None if _given is not None else concurrent_plan(terms, sf, executor, cache)
        )
        block, at, split = None, None, None
        whole = common.get("budget")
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
                        spawned = _spawn_block(
                            ms, terms[plan["first"] : plan["stop"]],
                            terms[plan["spawn"] :], tables, b_filled, cache, plan,
                            say, block_args,
                        )  # fmt: skip
                        if spawned is None:  # serially, here, in term order
                            pinned.close()
                            n = len(steps)
                            for t in terms[plan["first"] : plan["stop"]]:
                                one(t)
                            moved = steps[n:]
                            del steps[n:]
                            steps[at:at] = moved
                        else:
                            block, split = spawned
                            pinned.callback(_share_back, common, whole)
                    if block is not None:
                        # Issue #456: this process's share of the threads and
                        # of the memory while the child runs, all once it ends.
                        _share(common, whole, split if block.running else None)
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
    "a_tables",
    "flag_corrected",
    "k_alone",
    "primary",
    "run",
]
