# SPDX-License-Identifier: GPL-3.0-or-later
# Follows CASA statwt's rules as read in casa6's source (LGPL-2.0-or-later);
# casadocs' statwt page states the same rules (research/mit-relicense-audit.md,
# update 2026-11-26).
"""Empirical re-weighting after apply (issue #55, research/apply-reweight.md):
a statwt-like stage, `apply.reweight`, off by default.

Per baseline, time block (a scan, or `timebin` seconds within one) and block of
`chanbin` channels, the variance of the noise is estimated from CORRECTED_DATA:

- `stokes_v`: V = (XY - YX) / (2i), pure noise on linear feeds with an empty V
  sky; the per-correlation variance is `2 var(V)`, one weight for all four;
- `stokes_v_diff` (issue #417, research/vdiff-reweight-417.md): as
  `stokes_v`, from adjacent dumps' differences (V(t+1) - V(t))/sqrt(2) of each
  baseline and channel within a group, which cancel slowly varying V (sky,
  leakage) and keep the noise's variance; a group of one dump uses adjacent
  channels' differences;
- `residual`: CORRECTED_DATA - MODEL_DATA per correlation, as CASA's
  `statwt(datacolumn='residual')`.

A block's variance is `(var_re + var_im) / 2` (statwt's), by `classic` (statwt's
estimator, divisor N), `mad` (`(1.4826 MAD)^2`, robust to RFI residue) or
`clipped` (issue #48, research/weights-48.md: an iteratively 3-sigma clipped
variance with the exact truncation factor, as efficient as `classic` on
Gaussian noise and robust to large outliers), in the Rust core
(`snelkat_core::reweight`). Blocks with fewer than `minsamp` valid samples are
filled, in order: when `smooth > 0`, a running median of width `smooth` over the
group's blocks, then the group's median; when `fill` (issue #48), the same
baseline and channel block pooled over the field's scans (the count-weighted
mean of their estimates, when the pooled count reaches `minsamp`), then the
median over the scan's baselines of that channel block. What stays empty gets
weight 0. Weights `1 / variance` go to WEIGHT_SPECTRUM, and WEIGHT gets each
correlation's median over the row's weighted channels; flags are not changed
(statwt flags empty blocks). The weights replaced are kept: the write-back
session saves them as weight version `snel_original` before its first weight
write (issue #536, `snel weightversions`).
"""

import time
import warnings
from dataclasses import dataclass

import numpy as np

MODES = ("off", "residual", "stokes_v", "stokes_v_diff")
STATISTICS = ("classic", "mad", "clipped")
XY, YX = 1, 2


@dataclass(frozen=True)
class Settings:
    mode: str = "off"
    chanbin: int = 16
    timebin: str = "scan"
    statistic: str = "clipped"
    minsamp: int = 200
    smooth: int = 5
    fill: bool = True

    @classmethod
    def of(cls, cfg):
        s = cls(**{k: cfg[k] for k in cls.__dataclass_fields__ if k in cfg})
        s.check()
        return s

    def check(self):
        if self.mode not in MODES:
            raise ValueError(f"reweight.mode must be one of {MODES}")
        if self.statistic not in STATISTICS:
            raise ValueError(f"reweight.statistic must be one of {STATISTICS}")
        if int(self.chanbin) < 1 or int(self.minsamp) < 1 or int(self.smooth) < 0:
            raise ValueError(
                "reweight: chanbin and minsamp at least 1, smooth at least 0"
            )
        self.timebin_s()

    def timebin_s(self):
        """None for one block per scan, else the block length in seconds."""
        if self.timebin == "scan":
            return None
        text = str(self.timebin).removesuffix("s")
        try:
            value = float(text)
        except ValueError:
            raise ValueError(
                f"reweight.timebin {self.timebin!r}: scan or seconds, such as 120s"
            ) from None
        if not value > 0:
            raise ValueError("reweight.timebin must be positive")
        return value


def block_variances(values, valid, group, ngroup, chanbin, statistic, minsamp):
    """`(var, count)` of shape `(ngroup, nblock)` from complex `values`
    `(row, chan)`, boolean `valid` and `group` per row (the Rust kernel)."""
    from . import core

    ext = core.extension()
    values = np.ascontiguousarray(values, np.complex64)
    nchan = values.shape[1]
    nblock = -(-nchan // int(chanbin))
    var = np.zeros(ngroup * nblock, np.float64)
    count = np.zeros(ngroup * nblock, np.uint64)
    ext.reweight_variances(
        nchan, int(chanbin), int(ngroup), values.view(np.float32).reshape(-1),
        np.ascontiguousarray(valid, np.uint8).reshape(-1),
        np.ascontiguousarray(group, np.uint32), statistic, int(minsamp), var, count,
    )  # fmt: skip
    return var.reshape(ngroup, nblock), count.reshape(ngroup, nblock)


def regularise(var, smooth):
    """Fill NaN blocks along the channel axis: a running median of width
    `smooth` (NaNs ignored), then each group's median; `smooth == 0` leaves
    them NaN (weight 0). Groups without any finite block stay NaN."""
    if not smooth or var.size == 0:
        return var
    finite = np.isfinite(var)
    if finite.all():
        return var.copy()
    out = var.copy()
    half = int(smooth) // 2
    # Issue #48 revision R1 (research/weights-48.md section 9): only the NaN
    # blocks are filled, so rows that are already finite or all-NaN need no
    # window medians, and rows with holes evaluate _nanmedian only at holes.
    need_rows = np.flatnonzero((~finite).any(axis=1) & finite.any(axis=1))
    for g in need_rows:
        row = var[g]
        holes = np.flatnonzero(~finite[g])
        fallback = None
        for idx in holes:
            i = int(idx)
            val = _nanmedian(row[max(0, i - half) : i + half + 1])
            if not np.isfinite(val):
                if fallback is None:
                    fallback = float(np.nanmedian(row))
                val = fallback
            out[g, i] = val
    return out


def _nanmedian(x):
    x = x[np.isfinite(x)]
    return np.median(x) if x.size else np.nan


def _unique_int_rows(cols):
    """Lexicographically sorted unique integer rows `(m, k)` and `inverse`
    `(n,)`, matching `np.unique(np.stack(cols, 1), axis=0, return_inverse=True)`
    without 2-D structured-void sorting when the mixed-radix span fits int64."""
    arrays = [np.asarray(c, np.int64) for c in cols]
    n = len(arrays[0])
    if n == 0:
        return np.zeros((0, len(arrays)), np.int64), np.zeros(0, np.int64)
    mins = [int(a.min()) for a in arrays]
    spans = [int(a.max()) - mn + 1 for a, mn in zip(arrays, mins)]
    prod = 1
    for sp in spans:
        prod *= sp
    if prod < (1 << 62):
        packed = arrays[0] - mins[0]
        for a, mn, sp in zip(arrays[1:], mins[1:], spans[1:]):
            packed = packed * sp + (a - mn)
        _, first, inv = np.unique(packed, return_index=True, return_inverse=True)
        uniq = np.stack([a[first] for a in arrays], axis=1)
        return uniq, inv.reshape(-1)
    uniq, inv = np.unique(np.stack(arrays, axis=1), axis=0, return_inverse=True)
    return uniq.reshape(-1, len(arrays)).astype(np.int64), inv.reshape(-1)


def _groups(ms_rows, a1, a2, times, scans, timebin, fields=None):
    """Group index per row: (scan, time block, baseline) in sorted order, the
    number of groups, and the groups' keys `(ngroup, 5)`: field (0 without
    `fields`), scan, time block, antenna, antenna."""
    n = len(times)
    if timebin is None or n == 0:
        tblock = np.zeros(n, np.int64)
    elif scans[0] == scans[-1] and bool((scans == scans[0]).all()):
        tblock = np.floor((times - times.min()) / timebin).astype(np.int64)
    else:
        u_sc, sc_inv = np.unique(scans, return_inverse=True)
        sc_inv = sc_inv.reshape(-1)
        tmin = np.full(len(u_sc), np.inf)
        np.minimum.at(tmin, sc_inv, times)
        tblock = np.floor((times - tmin[sc_inv]) / timebin).astype(np.int64)
    lo, hi = np.minimum(a1, a2), np.maximum(a1, a2)
    uniq, inverse = _unique_int_rows((scans, tblock, lo, hi))
    fld = np.zeros(len(uniq), np.int64)
    if fields is not None and n:
        fld[inverse] = np.asarray(fields, np.int64)
    keys = np.concatenate([fld[:, None], uniq], 1)
    ngroup = len(uniq)
    return inverse.astype(np.uint32), ngroup, keys


def differenced(v, ok, group, times):
    """`(d, ok)` of `stokes_v_diff` (issue #417, research/vdiff-reweight-417.md):
    per group (`group` per row of `v`, `(row, chan)`), its rows ordered by
    `times`, each row after the first holds (V(row) - V(previous))/sqrt(2),
    valid where both samples are; the first row of a group holds none. A
    group of one row holds (V(c+1) - V(c))/sqrt(2) of its channels instead
    (the last channel none)."""
    v = np.asarray(v)
    ok = np.asarray(ok, bool)
    n = v.shape[0]
    d = np.zeros_like(v)
    good = np.zeros(ok.shape, bool)
    if n == 0:
        return d, good
    group = np.asarray(group, np.int64)
    order = np.lexsort((np.asarray(times), group))
    same = group[order[1:]] == group[order[:-1]]
    cur, prev = order[1:][same], order[:-1][same]
    d[cur] = (v[cur] - v[prev]) / np.sqrt(2.0)
    good[cur] = ok[cur] & ok[prev]
    single = np.bincount(group)[group] == 1
    if single.any() and v.shape[1] > 1:
        r = np.flatnonzero(single)
        d[r, :-1] = (v[r, 1:] - v[r, :-1]) / np.sqrt(2.0)
        good[r, :-1] = ok[r, 1:] & ok[r, :-1]
    return d, good


def estimate(read, rows, settings, nchan, fit=None, chans_per_read=None, details=False):
    """Variances per (group, block[, correlation]) for the MS `rows` (one
    scan or several; groups never cross scans).

    `read(name, rows, chans)` reads a column, `chans` a slice of channels;
    the data are read `chans_per_read` channels at a time (a multiple of
    `chanbin`; default all). `fit` (research: held-out tests) is a boolean per
    row of the rows the statistics may use (default all). Returns
    `(group per row, var)`: var `(ngroup, nblock)` for `stokes_v` and
    `stokes_v_diff` (the
    per-correlation variance `2 var(V)`) or `(ngroup, nblock, 4)` for
    `residual`, after `regularise`. With `details`, a third item: a dict with
    the groups' `keys` (`_groups`), the `raw` estimate of every block with a
    sample and its `count`, for `fill`."""
    rows = np.asarray(rows, np.int64)
    a1, a2 = read("ANTENNA1", rows, None), read("ANTENNA2", rows, None)
    times, scans = read("TIME", rows, None), read("SCAN_NUMBER", rows, None)
    fields = read("FIELD_ID", rows, None) if details else None
    group, ngroup, keys = _groups(rows, a1, a2, times, scans, settings.timebin_s(),
                                  fields)  # fmt: skip
    flag_row = read("FLAG_ROW", rows, None).astype(bool) | (a1 == a2)
    if fit is not None:
        flag_row = flag_row | ~np.asarray(fit, bool)
    cb, stat, ms_ = int(settings.chanbin), settings.statistic, int(settings.minsamp)
    step = nchan if not chans_per_read else max(cb, int(chans_per_read) // cb * cb)
    parts, counts = [], []
    for c0 in range(0, nchan, step):
        chans = slice(c0, min(nchan, c0 + step))
        corrected = read("CORRECTED_DATA", rows, chans)
        flag = read("FLAG", rows, chans).astype(bool) | flag_row[:, None, None]
        if settings.mode in ("stokes_v", "stokes_v_diff"):
            v = (corrected[..., XY] - corrected[..., YX]) / 2j
            ok = ~(flag[..., XY] | flag[..., YX])
            if settings.mode == "stokes_v_diff":
                v, ok = differenced(v, ok, group, times)
            var, count = block_variances(v, ok, group, ngroup, cb, stat, 1)
            parts.append(2.0 * var)
            counts.append(count)
            continue
        res = corrected - read("MODEL_DATA", rows, chans)
        per, cnt = [], []
        for c in range(res.shape[-1]):
            var, count = block_variances(
                res[..., c], ~flag[..., c], group, ngroup, cb, stat, 1
            )
            per.append(var)
            cnt.append(count)
        parts.append(np.stack(per, -1))
        counts.append(np.stack(cnt, -1))
    raw = np.concatenate(parts, axis=1)
    count = np.concatenate(counts, axis=1)
    var = np.where((count >= max(1, ms_)) & np.isfinite(raw), raw, np.nan)
    if var.ndim == 2:
        var = regularise(var, settings.smooth)
    else:
        var = np.stack(
            [regularise(var[..., c], settings.smooth) for c in range(var.shape[-1])],
            -1,
        )
    if details:
        return group, var, {"keys": keys, "raw": raw, "count": count}
    return group, var


def fill(var, keys, raw, count, minsamp):
    """Fill the NaN blocks of `var` (the groups of several scans,
    concatenated; `keys` as `_groups`') in order: (1) the same field,
    baseline and channel block pooled over its groups in every scan and time
    block, the count-weighted mean of their `raw` estimates, when the pooled
    `count` reaches `minsamp`; (2) the median over the baselines of the same
    scan and time block of the finite values of that channel block. Returns
    `(var, filled)`, `filled` the number of blocks (per correlation) filled at
    each step."""
    var = var.copy()
    count = np.asarray(count)
    good = (count > 0) & np.isfinite(raw)
    raw = np.where(good, raw, 0.0)
    eff_count = np.where(good, count, 0)
    filled = {"pooled": 0, "array": 0}
    if not len(keys):
        return var, filled
    _, bl = _unique_int_rows((keys[:, 0], keys[:, 3], keys[:, 4]))
    shape = (int(bl.max()) + 1, *var.shape[1:])
    wsum, csum = np.zeros(shape), np.zeros(shape)
    np.add.at(wsum, bl, raw * eff_count)
    np.add.at(csum, bl, eff_count.astype(np.float64))
    with np.errstate(invalid="ignore", divide="ignore"):
        pooled = np.where(csum >= max(1, int(minsamp)), wsum / csum, np.nan)
    hole = ~np.isfinite(var)
    take = hole & np.isfinite(pooled[bl])
    var[take] = pooled[bl][take]
    filled["pooled"] = int(take.sum())
    if not (~np.isfinite(var)).any():
        return var, filled
    _, tb = _unique_int_rows((keys[:, 1], keys[:, 2]))
    order = np.argsort(tb, kind="stable")
    stb = tb[order]
    bounds = np.flatnonzero(np.r_[True, stb[1:] != stb[:-1]])
    ends = np.r_[bounds[1:], len(stb)]
    for s, e in zip(bounds, ends):
        idx = order[s:e]
        block = var[idx]
        hole = ~np.isfinite(block)
        if not hole.any():
            continue
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            med = np.nanmedian(block, axis=0)
        take = hole & np.isfinite(med)[None]
        block[take] = np.broadcast_to(med, block.shape)[take]
        var[idx] = block
        filled["array"] += int(take.sum())
    return var, filled


def estimate_rows(read, rows, settings, nchan, fit=None, chans_for_scan=None):
    """`estimate` scan by scan over `rows`, then `fill` across the scans when
    `settings.fill`. `chans_for_scan(nrow)` gives the channels per read for a
    scan of `nrow` rows (default all); `fit` as `estimate`'s, per row of
    `rows`. Returns `(gid, var, filled)`: `gid` the group of each of `rows` (in
    `rows`' order) in the concatenated `var`."""
    rows = np.asarray(rows, np.int64)
    scans = read("SCAN_NUMBER", rows, None)
    gid = np.zeros(len(rows), np.int64)
    tables, keys, raws, counts, offset = [], [], [], [], 0
    for s in np.unique(scans):
        sel = np.flatnonzero(scans == s)
        step = chans_for_scan(len(sel)) if chans_for_scan else None
        group, var, extra = estimate(
            read, rows[sel], settings, nchan,
            fit=None if fit is None else np.asarray(fit, bool)[sel],
            chans_per_read=step, details=True,
        )  # fmt: skip
        gid[sel] = group.astype(np.int64) + offset
        offset += var.shape[0]
        tables.append(var)
        keys.append(extra["keys"])
        raws.append(extra["raw"])
        counts.append(extra["count"])
    filled = {"pooled": 0, "array": 0}
    if not tables:
        return gid, np.zeros((0, 1)), filled
    var = np.concatenate(tables, 0)
    if settings.fill:
        var, filled = fill(var, np.concatenate(keys, 0), np.concatenate(raws, 0),
                           np.concatenate(counts, 0), settings.minsamp)  # fmt: skip
    return gid, var, filled


def weights_of(var, group, nchan, chanbin, ncorr=4):
    """WEIGHT_SPECTRUM `(row, chan, corr)` float32 from `var` per group and
    block (`stokes_v`: one value for every correlation): `1 / var`, 0 where the
    variance is not finite or not positive."""
    with np.errstate(divide="ignore", invalid="ignore"):
        w = np.where(np.isfinite(var) & (var > 0), 1.0 / var, 0.0)
    block = np.arange(nchan) // int(chanbin)
    per = w[group][:, block]  # (row, chan[, corr])
    if per.ndim == 2:
        per = np.repeat(per[..., None], ncorr, axis=2)
    return per.astype(np.float32)


def row_weight(wsp, flag):
    """WEIGHT per row and correlation as CASA's statwt sets it: the median of
    the row's new weights over its unflagged channels with a positive weight
    (0 when none)."""
    use = (wsp > 0) & ~np.asarray(flag, bool)
    x = np.where(use, wsp.astype(np.float64), np.nan)
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        med = np.nanmedian(x, axis=1)
    return np.where(use.any(1), med, 0.0).astype(np.float32)


# Bytes per cell-correlation an estimate holds at once (CORRECTED and MODEL
# complex64, FLAG, the residual or V), for sizing the channel slices.
READ_BYTES = 40


def chans_for(nrow, nchan, ncorr, chanbin, budget_bytes):
    """Channels per read so that one scan's slice fits `budget_bytes` (a
    multiple of `chanbin`, at least one block)."""
    if not budget_bytes:
        return nchan
    per_chan = max(1, nrow * ncorr * READ_BYTES)
    n = int(budget_bytes // per_chan) // int(chanbin) * int(chanbin)
    return max(int(chanbin), min(nchan, n))


def stage(w, rows, settings, chunk_rows, chans_per_read=None, budget_bytes=None):
    """The re-weighting stage on the MS rows `rows` through the write-back
    session `w`, one scan at a time, each read in channel slices that fit
    `budget_bytes` (or `chans_per_read` channels); returns a summary. Rows
    outside `rows` keep their weights."""
    started = time.perf_counter()
    rows = np.unique(np.asarray(rows, np.int64))
    nchan, ncorr = w.cell

    def step(nrow):
        return chans_per_read or chans_for(nrow, nchan, ncorr, settings.chanbin,
                                           budget_bytes)  # fmt: skip

    def read_rows(name, r, chans=None):
        r = np.asarray(r, np.int64)
        m = len(r)
        if (
            m > 0
            and r[-1] - r[0] == m - 1
            and (m == 1 or bool((r[1:] == r[:-1] + 1).all()))
        ):
            return w.read(name, int(r[0]), m, chans=chans)
        return w.read_rows(name, r, chans=chans)

    gid, var, filled = estimate_rows(read_rows, rows, settings, nchan,
                                     chans_for_scan=step)  # fmt: skip
    w.keep_weights()
    w.ensure_column("WEIGHT_SPECTRUM")
    fields = np.unique(np.asarray(w.read("FIELD_ID", 0, w.nrows))[rows])
    for name in ("WEIGHT_SPECTRUM", "WEIGHT"):
        w.start_column(name, fields)
    pos = np.full(w.nrows, -1, np.int64)
    pos[rows] = np.arange(len(rows))
    written = zero_unflagged = 0
    per_field = {}  # FIELD id: [unflagged cells, those with weight > 0]
    for start, n in w.chunks(chunk_rows):
        here = pos[start : start + n]
        mine = here >= 0
        if not mine.any():
            continue
        all_mine = bool(mine.all())
        new = weights_of(
            var, gid[here if all_mine else here[mine]], nchan, settings.chanbin, ncorr
        )
        raw_flag = w.read("FLAG", start, n)
        flag = np.asarray(raw_flag if all_mine else raw_flag[mine], bool)
        new_wt = row_weight(new, flag)
        if all_mine:
            ws = new
            wt = new_wt
        else:
            ws = w.read("WEIGHT_SPECTRUM", start, n)
            wt = w.read("WEIGHT", start, n)
            ws[mine] = new
            wt[mine] = new_wt
        zero_unflagged += int(np.count_nonzero((new == 0) & ~flag))
        raw_fid = np.asarray(w.read("FIELD_ID", start, n))
        fid = raw_fid if all_mine else raw_fid[mine]
        for f in np.unique(fid):
            k = fid == f
            tally = per_field.setdefault(int(f), [0, 0])
            tally[0] += int(np.count_nonzero(~flag[k]))
            tally[1] += int(np.count_nonzero((new[k] > 0) & ~flag[k]))
        w.write("WEIGHT_SPECTRUM", start, ws)
        w.write("WEIGHT", start, wt)
        written += int(mine.sum())
    for name in ("WEIGHT_SPECTRUM", "WEIGHT"):
        w.finish_column(name)
    finite = np.isfinite(var) & (var > 0)
    return {
        "mode": settings.mode,
        "chanbin": int(settings.chanbin),
        "timebin": settings.timebin,
        "statistic": settings.statistic,
        "minsamp": int(settings.minsamp),
        "smooth": int(settings.smooth),
        "fill": bool(settings.fill),
        "filled_blocks": filled,
        "unflagged_cells_at_weight_0": zero_unflagged,
        # issue #475: the fields whose every unflagged cell got weight 0
        "fields_all_weight_0": sorted(
            f
            for f, (unflagged, weighted) in per_field.items()
            if unflagged and not weighted
        ),
        "rows": written,
        "groups": int(var.shape[0]),
        "blocks_with_weight": float(finite.mean()) if finite.size else 0.0,
        "wall_seconds": time.perf_counter() - started,
    }


def unreachable(rows, fields, settings, nchan):
    """{FIELD id: most samples a block of it can have} for the `fields` whose
    every block stays below `minsamp` even unflagged (issue #475), so that
    nothing can fill them and the stage gives their rows weight 0. `rows`:
    the MAIN columns FIELD_ID, SCAN_NUMBER, TIME, ANTENNA1, ANTENNA2 (as
    `core_pipeline.inspect_ms` keeps them). A block's samples are its rows
    (one per integration) times `chanbin` channels; with `fill`, a
    baseline's blocks pooled over every scan of the field count together."""
    chans = min(int(settings.chanbin), int(nchan))
    out = {}
    for field in fields:
        m = np.asarray(rows["FIELD_ID"]) == int(field)
        if not m.any():
            continue
        group, ngroup, keys = _groups(
            None, np.asarray(rows["ANTENNA1"])[m], np.asarray(rows["ANTENNA2"])[m],
            np.asarray(rows["TIME"])[m], np.asarray(rows["SCAN_NUMBER"])[m],
            settings.timebin_s(),
        )  # fmt: skip
        per_group = np.bincount(group, minlength=ngroup)
        best = int(per_group.max()) * chans
        if settings.fill:
            _, bl = _unique_int_rows((keys[:, 3], keys[:, 4]))
            pooled = np.bincount(bl, weights=per_group)
            best = max(best, int(pooled.max()) * chans)
        if best < int(settings.minsamp):
            out[int(field)] = best
    return out


def session_rows(w, fields, scans=None):
    """The MS rows of `fields` (FIELD_ID values), and of `scans` when given,
    read through the write-back session `w` (a second reader would drop its
    lock)."""
    fid = w.read("FIELD_ID", 0, w.nrows)
    keep = np.isin(fid, list(fields))
    if scans:
        keep &= np.isin(w.read("SCAN_NUMBER", 0, w.nrows), list(scans))
    return np.flatnonzero(keep)
