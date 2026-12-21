# SPDX-License-Identifier: MIT
"""Residual flags at the gain solve, `calibrate.solver_flags` (issue #58,
research/solver-flags.md section 3.1).

After a G or B term has solved on a field, `flag_pass(fld, tb, sol, cfg,
write)` forms the residual `d - g_p m g_q^*` on the field's unaveraged
cells, in the frame of the solve (`snel.cal_gain._Field.prepare`: data with
the lower types corrected, model with the higher types corrupted), and per
solution interval (one statistics chunk: the interval's rows times every
channel) runs `snel._core.flag_residual_solver`:

- `mode: quartical`: QuartiCal 0.2.7's `mad_flags` rule (diagonal
  correlations, unwhitened, `threshold_bl` = `sigma`, `threshold_global` =
  `global_sigma`, `max_deviation` 0);
- `mode: rang`: the antenna-factorised rule of `flag.residual`;

then `min_cells` and `guard` per baseline. Cells that take no part: flagged
in any correlation, FLAG_ROW, outside the solve's `uvrange`, an
autocorrelation, a zero or non-finite parallel hand of data or model, a zero
parallel-hand weight, or a flagged gain of either antenna. `write(rows, new)`
OR-s the new flags into FLAG (all correlations).

`rounds(...)` runs passes and re-solves: pass, write, re-solve, up to
`cfg["rounds"]` times or until a pass adds nothing, and checks the tripwire.
QuartiCal's own `mad_flags` is one pass after its solve, without a re-solve.
"""

import numpy as np

from . import core, core_chunks

# Field rows read per block for the residual (about 270 MB of cells at 1,024
# channels); results do not depend on it.
BLOCK_CELLS = 2**28 // 100
NOISE_BLOCK = 16  # the snelkat rule's channels per noise block (flag.residual)


class TripwireFired(RuntimeError):
    """A re-solve flagged more of a term's solutions than the tripwire allows."""


def _ext():
    return core.extension()


def settings(cfg):
    """The flag pass's settings from `calibrate.solver_flags`."""
    return {
        "quartical": cfg["mode"] == "quartical",
        "sigma": float(cfg["sigma"]),
        "global_sigma": float(cfg["global_sigma"]),
        "persist": float(cfg["persist"]),
        "block": NOISE_BLOCK,
        "guard": float(cfg["guard"]),
        "min_cells": int(cfg["min_cells"]),
    }


def selects(terms, kind, name):
    """True when `calibrate.solver_flags.terms` flags the term of type `kind`
    named `name`: G and B terms only, by type (G, B) or by name, such as
    Gsec (research/solver-flags-2.md section 3)."""
    return kind in ("G", "B") and (kind in terms or name in terms)


def _freq_bins(sol, nchan):
    nfreq = sol.gains.shape[1]
    if nfreq == 1:
        return np.zeros(nchan, np.uint32)
    if nfreq == nchan:
        return np.arange(nchan, dtype=np.uint32)
    raise ValueError(f"solver_flags: {nfreq} frequency bins over {nchan} channels")


def _excluded(arr, fld, pos):
    """(row, chan) cells that take no part in the statistics. On complex64
    data and model, float32 weights and bool flags of the full shape, C
    order, in the core (`flag_residual_excluded`, issue #435, the same cells
    as the numpy form below, tested); otherwise in numpy."""
    data, model = np.asarray(arr["data"]), np.asarray(arr["model"])
    weights, flags = np.asarray(arr["weights"]), np.asarray(arr["flag"])
    if (
        data.ndim == 3
        and data.shape[2] == 4
        and all(
            x.shape == data.shape and x.dtype == t and x.flags.c_contiguous
            for x, t in (
                (data, np.complex64),
                (model, np.complex64),
                (weights, np.float32),
                (flags, np.bool_),
            )
        )
    ):
        nrow, nchan = data.shape[:2]
        out = _ext().flag_residual_excluded(
            data.view(np.float32).reshape(-1),
            model.view(np.float32).reshape(-1),
            weights.reshape(-1),
            flags.view(np.uint8).reshape(-1),
            nrow,
            nchan,
        )
        out = out.reshape(nrow, nchan).view(bool)
        out |= (fld.flag_row[pos] | fld.auto[pos])[:, None]
        return out
    return _excluded_numpy(arr, fld, pos)


def _excluded_numpy(arr, fld, pos):
    flag = np.asarray(arr["flag"], bool).any(-1)
    flag |= (fld.flag_row[pos] | fld.auto[pos])[:, None]
    for key in ("data", "model"):
        v = np.asarray(arr[key])[..., (0, 3)]
        flag |= ~np.isfinite(v).all(-1) | (v == 0).any(-1)
    w = np.asarray(arr["weights"])[..., (0, 3)]
    flag |= (w == 0).any(-1)
    return flag


def _residual_cells_with_bins(
    arr, fld, pos, time_bin, gains_f64, gflags_u8, ntime, nfreq, fb
):
    data = np.ascontiguousarray(arr["data"], np.complex64)
    nrow, nchan = data.shape[:2]
    model = np.ascontiguousarray(
        np.broadcast_to(arr["model"], data.shape), np.complex64
    )
    res, bad = _ext().flag_residual_diag(
        data.view(np.float32).reshape(-1),
        model.view(np.float32).reshape(-1),
        nrow,
        nchan,
        np.ascontiguousarray(fld.meta["ANTENNA1"][pos], np.uint32),
        np.ascontiguousarray(fld.meta["ANTENNA2"][pos], np.uint32),
        time_bin,
        fb,
        gains_f64,
        gflags_u8,
        ntime,
        nfreq,
        fld.nant,
    )
    excl = _excluded(arr, fld, pos) | bad.reshape(nrow, nchan).astype(bool)
    return res.view(np.complex64).reshape(nrow, nchan, 2), excl


def residual_cells(arr, fld, pos, gains, gflags, fb):
    """The residual `(n, nchan, 2)` complex64 and the excluded cells of field
    rows `pos` from their prepared arrays `arr` (`fld.prepare` of the
    undivided data: `data`, `model`, `weights`, `flag`); `gains` and `gflags`
    are one interval's `(1, nfreq, nant, 2)` solutions."""
    gains = np.ascontiguousarray(gains, np.complex128)
    gflags = np.ascontiguousarray(gflags, np.uint8)
    nrow = np.asarray(arr["data"]).shape[0]
    return _residual_cells_with_bins(
        arr,
        fld,
        pos,
        np.zeros(nrow, np.uint32),
        gains.reshape(-1).view(np.float64),
        gflags.reshape(-1),
        1,
        gains.shape[1],
        fb,
    )


def interval_flags(fld, pos, res, excl, s):
    """`flag_residual_solver` on one interval (field rows `pos`, its residual
    and excluded cells, `settings(cfg)` `s`): `(new (n, nchan) bool,
    counts)`."""
    m = fld.meta
    nchan = res.shape[1]
    _, dump = np.unique(m["TIME"][pos], return_inverse=True)
    new, counts = _ext().flag_residual_solver(
        np.ascontiguousarray(res).view(np.float32).reshape(-1),
        np.ascontiguousarray(excl, np.uint8).reshape(-1),
        len(pos),
        nchan,
        np.ascontiguousarray(m["ANTENNA1"][pos], np.uint32),
        np.ascontiguousarray(m["ANTENNA2"][pos], np.uint32),
        np.ascontiguousarray(dump, np.uint32),
        fld.nant,
        s["quartical"],
        s["sigma"],
        s["global_sigma"],
        s["persist"],
        s["block"],
        s["guard"],
        s["min_cells"],
    )
    new = new.reshape(len(pos), nchan).astype(bool)
    return new, {k: int(v) for k, v in counts.items()}


def flag_pass(fld, tb, sol, cfg, write=None):
    """One pass over every solution interval of `sol` on field `fld` (rows'
    interval index `tb`), reading the MS in one sequential `block_rows` sweep
    and writing added flags in one `WriteBack` pass (issue #564). `cfg` is
    `calibrate.solver_flags`; `write(rows, new)` (MS row indices, `(row, chan)`
    bool) is called after the pass has read everything (`write.many(pending)`
    when offered by `or_writer`, else per interval). Returns the pass's record:
    totals and the per-interval counts."""
    s = settings(cfg)
    nchan = len(fld.freq)
    fb = _freq_bins(sol, nchan)
    block_rows = max(1, BLOCK_CELLS // max(1, nchan * 4))
    tb = np.asarray(tb, np.int64).reshape(-1)
    ntime = int(sol.gains.shape[0])
    nfreq = int(sol.gains.shape[1])
    valid_pos = np.flatnonzero((tb >= 0) & (tb < ntime))
    if not len(valid_pos):
        return {"cells": 0, "input_flagged": 0, "added": 0, "intervals": []}

    valid_tb = tb[valid_pos]
    order = np.argsort(valid_tb, kind="stable")
    sorted_tb = valid_tb[order]
    sorted_pos = valid_pos[order]
    cuts = np.flatnonzero(np.diff(sorted_tb) != 0) + 1
    pos_of = {
        int(g[0]): p
        for g, p in zip(np.split(sorted_tb, cuts), np.split(sorted_pos, cuts))
    }
    total_of = {t: len(p) for t, p in pos_of.items()}

    gains_c128 = np.ascontiguousarray(sol.gains, np.complex128)
    gflags_u8 = np.ascontiguousarray(
        np.broadcast_to(np.asarray(sol.flags, np.uint8), gains_c128.shape), np.uint8
    )
    gains_f64 = gains_c128.reshape(-1).view(np.float64)
    gflags_flat = gflags_u8.reshape(-1)

    parts = {}
    seen = {}
    done = {}
    from . import core_ms

    divided = fld.model_divided
    fld.model_divided = False  # the residual of the undivided data
    try:
        with core_ms.open_table(fld.ms) as reader:
            for s0 in range(0, len(valid_pos), block_rows):
                p = valid_pos[s0 : s0 + block_rows]
                cols = {
                    n: core_chunks.read_rows(reader, n, fld.rows[p]) for n in fld.cells
                }
                arr = fld.prepare(p, cols)
                del cols
                tb_p = np.ascontiguousarray(tb[p], np.uint32)
                res_blk, excl_blk = _residual_cells_with_bins(
                    arr,
                    fld,
                    p,
                    tb_p,
                    gains_f64,
                    gflags_flat,
                    ntime,
                    nfreq,
                    fb,
                )
                del arr
                blk_cuts = np.flatnonzero(np.diff(tb_p) != 0) + 1
                starts = [0, *blk_cuts.tolist()]
                ends = [*blk_cuts.tolist(), len(p)]
                for a, b in zip(starts, ends):
                    t = int(tb_p[a])
                    seg_len = b - a
                    if seg_len == total_of[t]:
                        res_t = res_blk[a:b]
                        excl_t = excl_blk[a:b]
                    else:
                        entry = parts.setdefault(t, ([], []))
                        entry[0].append(res_blk[a:b].copy())
                        entry[1].append(excl_blk[a:b].copy())
                        now = seen.get(t, 0) + seg_len
                        seen[t] = now
                        if now < total_of[t]:
                            continue
                        res_list, excl_list = parts.pop(t)
                        res_t = np.concatenate(res_list, axis=0)
                        excl_t = np.concatenate(excl_list, axis=0)
                    new, counts = interval_flags(fld, pos_of[t], res_t, excl_t, s)
                    done[t] = (new if counts["added"] else None, counts)
                del res_blk, excl_blk
    finally:
        fld.model_divided = divided

    intervals = []
    totals = {"cells": 0, "input_flagged": 0, "added": 0}
    pending = []
    for t in sorted(done):
        new, counts = done[t]
        if new is not None:
            pending.append((fld.rows[pos_of[t]], new))
        intervals.append({"interval": int(t), **counts})
        for k in totals:
            totals[k] += counts[k]
    # Written after the reader is closed: a second table object in this
    # process would drop the writer's lock (`core_writeback.WriteBack.read`).
    if write is not None and pending:
        many = getattr(write, "many", None)
        if many is not None:
            many(pending)
        else:
            for rows, new in pending:
                write(rows, new)
    return {**totals, "intervals": intervals}


def solution_flag_fraction(sol):
    return float(np.mean(sol.flags)) if sol.flags.size else 0.0


def rounds(fld, tb, sol, cfg, write, resolve, extra=None):
    """Flag passes and re-solves on one field: `(sol, extra, record)`, the
    last solve's solution, whatever else that solve returned with it, and
    the record. `sol` and `extra` are the first solve's; `resolve()` solves
    the term again on the MS's flags and returns `(solution, extra)`. When
    no pass adds a flag there is no re-solve and the first `extra` comes
    back (issue #431: it came back None, and `solution_times` failed on it).
    Raises `TripwireFired` (after writing the
    record into the exception's `record`) when the solutions' flagged
    fraction rises by more than `cfg["tripwire"]`."""
    first = solution_flag_fraction(sol)
    passes = []
    for _ in range(int(cfg["rounds"])):
        rec = flag_pass(fld, tb, sol, cfg, write)
        passes.append({k: v for k, v in rec.items()})
        if not rec["added"]:
            break
        sol, extra = resolve()
    last = solution_flag_fraction(sol)
    record = {
        "mode": cfg["mode"],
        "passes": passes,
        "added": int(sum(p["added"] for p in passes)),
        "solutions_flagged_first": first,
        "solutions_flagged_last": last,
        "resolved": sum(1 for p in passes if p["added"]),
    }
    if last - first > float(cfg["tripwire"]):
        err = TripwireFired(
            f"solver_flags: the flagged fraction of the solutions rose from "
            f"{first:.4f} to {last:.4f} (tripwire {cfg['tripwire']})"
        )
        err.record = record
        raise err
    return sol, extra, record


def or_writer(ms, *, flag_backup, stage, chunk_rows=None):
    """`write(rows, new)` that ORs `new` into FLAG through one
    `core_writeback.WriteBack` session per call (and `write.many(pending)` for
    one session across every interval of `flag_pass`, issue #564), contiguous
    row runs at a time."""
    from . import core_writeback

    def write_many(items):
        if not items:
            return
        if len(items) == 1:
            rows = np.asarray(items[0][0], np.int64)
            new = np.asarray(items[0][1], bool)
        else:
            rows = np.concatenate([np.asarray(r, np.int64) for r, _ in items])
            new = np.concatenate([np.asarray(n, bool) for _, n in items], axis=0)
        if not len(rows):
            return
        order = np.argsort(rows, kind="stable")
        rows, new = rows[order], new[order]
        cuts = np.flatnonzero(np.diff(rows) != 1) + 1
        with core_writeback.WriteBack(
            ms, flag_backup=flag_backup, stage=stage, chunk_rows=chunk_rows
        ) as w:
            for r, n in zip(np.split(rows, cuts), np.split(new, cuts)):
                start = int(r[0])
                flag = w.read("FLAG", start, len(r))
                flag |= n[..., None]
                w.write_flags(start, flag)

    def write(rows, new):
        write_many([(rows, new)])

    write.many = write_many
    return write
