# SPDX-License-Identifier: MIT
"""`snel split`: select and average a Measurement Set into a new one
(issue #363), on snelkat's own table writer, with no CASA.

    snel split MS OUT [--field F,...] [--scan S] [--datacolumn data]
        [--chanbin N] [--timebin SECONDS] [--overwrite]

The first step MeerKAT users run on 4k and 32k data (CARACal's `transform`,
oxkat's `mstransform`): fewer channels and dumps once, before the chain,
rather than per stage. Clean-room from CASA's documentation of `split` and
`mstransform` (CASA is LGPL; no code is used).

What OUT holds:

- MAIN: the selected rows (`--field` names or ids, `--scan` in CASA's scan
  syntax, as a calibration term's `scan`), averaged by `--chanbin` channels
  and `--timebin` seconds; the visibilities of `--datacolumn` (`data`,
  `corrected` or `model`) written as DATA, with FLAG, WEIGHT, SIGMA and
  WEIGHT_SPECTRUM. With neither average the rows are copied as they are
  (DATA, FLAG, WEIGHT, SIGMA and, when the MS has it, WEIGHT_SPECTRUM keep
  their bytes).
- Subtables: copied whole, and FIELD, ANTENNA and the other ids are not
  renumbered (CASA's `reindex=False`); SPECTRAL_WINDOW's row of the
  selection's spectral window gets the averaged channels.

Averaging rule (one rule for channels, times and both):

- A bin's samples are the input cells of one baseline, correlation and
  output channel within one time bin. Each sample's weight is its
  WEIGHT_SPECTRUM (WEIGHT where the MS has none).
- With unflagged samples: the weighted mean of the unflagged samples, FLAG
  false, WEIGHT_SPECTRUM the sum of their weights (a plain mean, weight 0,
  when they all weigh 0). With none: the weighted mean of all samples, FLAG
  true, WEIGHT_SPECTRUM the sum of all weights.
- WEIGHT per correlation: the mean of WEIGHT_SPECTRUM over the row's
  unflagged channels (all channels when every one is flagged); SIGMA is
  1/sqrt(WEIGHT), 0 where WEIGHT is 0.
- Channels: `chanbin` adjacent channels; a last, shorter bin keeps the
  remainder. CHAN_FREQ is the bin's mean, CHAN_WIDTH, EFFECTIVE_BW and
  RESOLUTION the bin's sums.
- Time: bins of `timebin` seconds from the first integration of each scan
  and field, never across a scan, field, state, data description or
  baseline. TIME is the middle of the bin's span (first start to last end),
  INTERVAL that span, EXPOSURE and TIME_CENTROID the sum and the mean of the
  rows', UVW the mean weighted by the rows' unflagged weight (plain mean
  when it is 0), FLAG_ROW true when every cell is flagged.

These choices follow CASA's documentation; the agreement with CASA
mstransform within a written tolerance (DATA, WEIGHT_SPECTRUM, FLAG exact)
is the oracle row of issue #363, read on a host with CASA.
"""

import argparse
import shutil
import sys
import time
from pathlib import Path

import numpy as np

from . import core_ms, core_ms_write

COLUMNS = {"data": "DATA", "corrected": "CORRECTED_DATA", "model": "MODEL_DATA"}
# Input bytes per read block, roughly (visibilities, flags, weights).
BLOCK_BYTES = 256 * 2**20
# Scalar columns that identify a time-averaging group besides the bin.
GROUP_KEYS = (
    "DATA_DESC_ID",
    "FIELD_ID",
    "SCAN_NUMBER",
    "STATE_ID",
    "OBSERVATION_ID",
    "ARRAY_ID",
    "ANTENNA1",
    "ANTENNA2",
    "FEED1",
    "FEED2",
)
INT_COLUMNS = (*GROUP_KEYS, "PROCESSOR_ID")


class SplitError(ValueError):
    """The selection or the arguments cannot be split."""


def _fields(ms, given):
    """FIELD ids of `given` (names or ids, comma-separated)."""
    if not given:
        return None
    with core_ms.open_table(str(Path(ms) / "FIELD")) as t:
        names = [str(n) for n in t.getcol("NAME")]
    ids = []
    for item in (s.strip() for s in given.split(",")):
        if not item:
            continue
        if item in names:
            ids.append(names.index(item))
        elif item.isdigit() and int(item) < len(names):
            ids.append(int(item))
        else:
            raise SplitError(f"--field {item}: no such field ({', '.join(names)})")
    return ids


def chan_bins(nchan, chanbin):
    """Start channel of every output channel (the last bin may be shorter)."""
    if chanbin < 1:
        raise SplitError(f"--chanbin {chanbin}: give 1 or more")
    return np.arange(0, nchan, chanbin)


def plan(ms, field=None, scan=None, timebin=0.0):
    """The selection: input rows, their output group and the output rows'
    order. Returns a dict with `rows` (input rows, grouped and in output
    order), `starts` (first entry of each output row's group in `rows`) and
    the scalar columns of the selection."""
    with core_ms.open_table(str(ms)) as t:
        cols = {c: t.getcol(c) for c in (*INT_COLUMNS, "TIME", "INTERVAL")}
        nrows = t.nrows
    keep = np.ones(nrows, bool)
    fids = _fields(ms, field)
    if fids is not None:
        keep &= np.isin(cols["FIELD_ID"], fids)
    if scan:
        from . import cal_select

        try:
            keep &= cal_select.scan_mask(
                cal_select.scan_text(scan), cols["SCAN_NUMBER"]
            )
        except ValueError as exc:
            raise SplitError(f"--scan {scan}: {exc}") from None
    rows = np.flatnonzero(keep)
    if rows.size == 0:
        raise SplitError("the selection has no rows")
    ddids = np.unique(cols["DATA_DESC_ID"][rows])
    if ddids.size != 1:
        raise SplitError(
            f"the selection has data descriptions {ddids.tolist()}; split one "
            "spectral window at a time (select it with --field or --scan)"
        )
    if not (timebin and timebin > 0):  # rows as they are, in input order
        return {
            "rows": rows,
            "starts": np.arange(rows.size),
            "ddid": int(ddids[0]),
            "averaging_time": False,
            "nrows_in": nrows,
        }
    t = cols["TIME"][rows]
    # bins from the first integration of each (scan, field, state, ...)
    key = np.stack([cols[k][rows] for k in GROUP_KEYS[:6]], 1)
    _, run = np.unique(key, axis=0, return_inverse=True)
    run = run.ravel()
    first = np.full(run.max() + 1, np.inf)
    np.minimum.at(first, run, t)
    # a bin edge within a thousandth of an integration of a dump counts as
    # reached: timestamps jitter by microseconds (MeerKAT's 7.997 s dumps)
    slack = 1e-3 * cols["INTERVAL"][rows]
    tbin = np.floor((t - first[run] + slack) / timebin).astype(np.int64)
    # Output order: by the bin's first time, then baseline and the other ids
    # (rows stay time-ordered as the input is).
    full = np.stack([cols[k][rows].astype(np.int64) for k in GROUP_KEYS] + [tbin], 1)
    _, group = np.unique(full, axis=0, return_inverse=True)
    group = group.ravel()
    gstart = np.full(group.max() + 1, np.inf)
    np.minimum.at(gstart, group, t)
    order = np.lexsort(
        (
            rows,
            cols["ANTENNA2"][rows],
            cols["ANTENNA1"][rows],
            group,
            gstart[group],
        )
    )
    rows, group = rows[order], group[order]
    starts = np.flatnonzero(np.r_[True, group[1:] != group[:-1]])
    return {
        "rows": rows,
        "starts": starts,
        "ddid": int(ddids[0]),
        "averaging_time": bool(timebin and timebin > 0),
        "nrows_in": nrows,
    }


def _block_reader(t, rows):
    """`name -> values` for block `rows`: contiguous `getcol` when `rows` (or
    sorted unique `rows`) forms a consecutive slab, else ascending `getcol_rows`
    so tiled columns take `read_ascending`."""
    rows = np.asarray(rows)
    m = len(rows)
    if m == 0:
        return lambda name: t.getcol_rows(name, rows)
    if m == 1 or (rows[-1] - rows[0] == m - 1 and (rows[1:] == rows[:-1] + 1).all()):
        r0 = int(rows[0])
        return lambda name: t.getcol(name, r0, m)
    if (rows[1:] > rows[:-1]).all():
        return lambda name: t.getcol_rows(name, rows)
    order = np.argsort(rows)
    srows = rows[order]
    if not (srows[1:] > srows[:-1]).all():
        return lambda name: t.getcol_rows(name, rows)
    inv = np.empty(m, np.intp)
    inv[order] = np.arange(m)
    if srows[-1] - srows[0] == m - 1:
        r0 = int(srows[0])
        return lambda name: t.getcol(name, r0, m)[inv]
    return lambda name: t.getcol_rows(name, srows)[inv]


def _weights(t, rows, shape, has_ws, *, _read=None):
    read_col = _read if _read is not None else (lambda name: t.getcol_rows(name, rows))
    if has_ws:
        return read_col("WEIGHT_SPECTRUM").astype(np.float64)
    w = read_col("WEIGHT").astype(np.float64)  # (n, ncorr)
    return np.broadcast_to(w[:, None, :], shape)


def average(data, flag, weight, row_starts, chan_starts):
    """The averaging rule on one block: `data`, `flag`, `weight` (n, nchan,
    ncorr); rows `row_starts` and channels `chan_starts` start the bins.
    Returns (data, flag, weight spectrum) of the output cells.

    Each sum is `np.add.reduceat` over rows, then over channels, so the
    summation order (first element plus NumPy's pairwise sum of the rest)
    is fixed. Two shortcuts keep every bit (#538): with one row per bin the
    row pass is the identity and is skipped, and the counts are integers.
    The weighted-sum fallbacks (all cells, plain means) are summed only on
    the output rows that need one, by the same reductions."""
    n = data.shape[0]
    rows_identity = len(row_starts) == n
    good = ~flag
    w_good = np.where(good, weight, 0.0)

    def red(a, starts=row_starts, identity=rows_identity):
        if not identity:
            a = np.add.reduceat(a, starts, axis=0)
        return np.add.reduceat(a, chan_starts, axis=1)

    n_good = red(good.view(np.int8).astype(np.int32))
    sw_good = red(w_good)
    swd_good = red(w_good * data)
    any_good = n_good > 0
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = swd_good / sw_good
        wout = sw_good
        # cells whose good weights sum to 0, or with no good sample: the
        # plain mean of the good samples, or the (weighted) mean of all
        need = ~(any_good & (sw_good > 0))
        bins = np.flatnonzero(need.any(axis=(1, 2)))
        if len(bins):
            sel, starts = _bin_rows(row_starts, n, bins)
            d, g, w = data[sel], good[sel], weight[sel]
            ident = len(starts) == len(sel)
            sd_good = red(np.where(g, d, 0), starts, ident)
            ng = n_good[bins]
            sw_all = red(w, starts, ident)
            swd_all = red(w * d, starts, ident)
            count_all = (
                np.diff(np.r_[starts, len(sel)])[:, None, None]
                * np.diff(np.r_[chan_starts, data.shape[1]])[None, :, None]
            )
            sd_all = red(d, starts, ident)
            sub_good = np.where(sw_good[bins] > 0, mean[bins], sd_good / ng)
            mean_all = np.where(sw_all > 0, swd_all / sw_all, sd_all / count_all)
            ag = any_good[bins]
            mean[bins] = np.where(ag, sub_good, mean_all)
            wout = wout.copy()
            wout[bins] = np.where(ag, sw_good[bins], sw_all)
    return mean, ~any_good, wout


def _bin_rows(row_starts, n, bins):
    """The input rows of output rows `bins` and their bin starts in that
    selection."""
    ends = np.r_[row_starts[1:], n]
    lo, hi = row_starts[bins], ends[bins]
    sizes = hi - lo
    starts = np.r_[0, np.cumsum(sizes)[:-1]]
    sel = np.repeat(lo - starts, sizes) + np.arange(sizes.sum())
    return sel, starts


def _row_weight(ws, flag):
    """WEIGHT per correlation: the mean of WEIGHT_SPECTRUM over unflagged
    channels, over all channels where every one is flagged."""
    good = ~flag
    n = good.sum(1)
    with np.errstate(invalid="ignore", divide="ignore"):
        w_good = np.where(good, ws, 0).sum(1) / n
    return np.where(n > 0, w_good, ws.mean(1))


def _main_desc(nchan, ncorr, with_ws):
    w = core_ms_write
    tile = max(1, 32768 // max(1, nchan * ncorr))
    desc = [w.makearrcoldesc("DATA", 0j, shape=[nchan, ncorr], valuetype="complex")]
    names = ["DATA"]
    if with_ws:
        desc.append(
            w.makearrcoldesc(
                "WEIGHT_SPECTRUM", 0.0, shape=[nchan, ncorr], valuetype="float"
            )
        )
        names.append("WEIGHT_SPECTRUM")
    desc.append(w.makearrcoldesc("FLAG", False, shape=[nchan, ncorr]))
    desc.append(w.makearrcoldesc("WEIGHT", 0.0, shape=[ncorr], valuetype="float"))
    desc.append(w.makearrcoldesc("SIGMA", 0.0, shape=[ncorr], valuetype="float"))
    names.append("FLAG")
    dminfo = {
        f"*{i + 1}": {
            "TYPE": "TiledColumnStMan",
            "NAME": f"Tiled{name.title().replace('_', '')}",
            "COLUMNS": [name],
            "SPEC": {
                "DEFAULTTILESHAPE": [ncorr, nchan, tile * (8 if name == "FLAG" else 1)]
            },
        }
        for i, name in enumerate(names)
    }
    return desc, dminfo


def _copy_subtables(ms, out):
    """Every subtable of `ms` into `out`, replacing default_ms's empty ones;
    a subtable default_ms does not make is linked from MAIN's keywords."""
    made = {p.name for p in out.iterdir() if p.is_dir()}
    extra = []
    for sub in sorted(Path(ms).iterdir()):
        if not (sub.is_dir() and (sub / "table.dat").exists()):
            continue
        target = out / sub.name
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(sub, target)
        if sub.name not in made:
            extra.append(sub.name)
    return extra


def _spectral_window(out, spw, chan_starts, nchan_in):
    with core_ms_write.open_table(str(out / "SPECTRAL_WINDOW"), readonly=False) as t:
        freq = np.asarray(t.getcell("CHAN_FREQ", spw), np.float64)
        width = np.asarray(t.getcell("CHAN_WIDTH", spw), np.float64)
        if freq.size != nchan_in:
            raise SplitError(
                f"SPECTRAL_WINDOW row {spw} has {freq.size} channels, the data "
                f"{nchan_in}"
            )
        counts = np.diff(np.r_[chan_starts, nchan_in])
        t.putcell("CHAN_FREQ", spw, np.add.reduceat(freq, chan_starts) / counts)
        summed = np.add.reduceat(width, chan_starts)
        t.putcell("CHAN_WIDTH", spw, summed)
        for name in ("EFFECTIVE_BW", "RESOLUTION"):
            if name in t.colnames():
                values = np.asarray(t.getcell(name, spw), np.float64)
                t.putcell(name, spw, np.add.reduceat(values, chan_starts))
        nchan = t.getcol("NUM_CHAN")
        nchan[spw] = len(chan_starts)
        t.putcol("NUM_CHAN", nchan.astype(np.int32))


def split(
    ms,
    out,
    field=None,
    scan=None,
    datacolumn="data",
    chanbin=1,
    timebin=0.0,
    overwrite=False,
    log=None,
):
    """Write the selection of `ms`, averaged, as MS `out`; returns a
    summary dict."""
    started = time.perf_counter()
    ms, out = Path(ms), Path(out)
    if datacolumn.lower() not in COLUMNS:
        raise SplitError(f"--datacolumn {datacolumn}: give one of {', '.join(COLUMNS)}")
    column = COLUMNS[datacolumn.lower()]
    if out.resolve() == ms.resolve():
        raise SplitError("OUT is the input MS")
    if out.exists():
        if not overwrite:
            raise SplitError(f"{out} exists; pass --overwrite")
        shutil.rmtree(out)
    if timebin < 0:
        raise SplitError(f"--timebin {timebin}: give 0 (none) or more seconds")
    p = plan(ms, field, scan, timebin)
    rows, starts = p["rows"], p["starts"]
    with core_ms.open_table(str(ms)) as t:
        if column not in t.columns:
            raise SplitError(f"{ms} has no {column} column (--datacolumn)")
        has_ws = "WEIGHT_SPECTRUM" in t.columns
        if not has_ws:
            core_ms.check_fallback(t, "WEIGHT_SPECTRUM")
        nchan_in, ncorr = (
            t.getcol_rows("FLAG", rows[:1]).shape[1:] if rows.size else (0, 0)
        )
        chan_starts = chan_bins(nchan_in, int(chanbin))
        averaging = p["averaging_time"] or int(chanbin) > 1
        with_ws = has_ws or averaging
        nout = len(starts)
        desc, dminfo = _main_desc(len(chan_starts), ncorr, with_ws)
        w = core_ms_write.default_ms(str(out), desc, dminfo)
        try:
            w.addrows(nout)
            block = max(1, BLOCK_BYTES // max(1, nchan_in * ncorr * 21))
            # whole output groups per block
            ends = np.r_[starts[1:], rows.size]
            g0 = 0
            while g0 < nout:
                g1 = g0 + 1
                while g1 < nout and ends[g1] - starts[g0] <= block:
                    g1 += 1
                r0, r1 = starts[g0], ends[g1 - 1]
                _block(
                    t, w, rows[r0:r1], starts[g0:g1] - r0, g0, column,
                    chan_starts, has_ws, with_ws, averaging,
                )  # fmt: skip
                if log:
                    log(f"rows {g1}/{nout}")
                g0 = g1
        finally:
            w.close()
    extra = _copy_subtables(ms, out)
    if extra:
        with core_ms_write.open_table(str(out), readonly=False) as w:
            for name in extra:
                w.putkeyword(name, f"Table: {out / name}")
    if int(chanbin) > 1:
        with core_ms.open_table(str(out / "DATA_DESCRIPTION")) as t:
            spw = int(t.getcol("SPECTRAL_WINDOW_ID")[p["ddid"]])
        _spectral_window(out, spw, chan_starts, nchan_in)
    return {
        "ms": str(ms),
        "out": str(out),
        "rows_in": int(p["nrows_in"]),
        "rows_selected": int(rows.size),
        "rows_out": int(nout),
        "channels_in": int(nchan_in),
        "channels_out": len(chan_starts),
        "datacolumn": column,
        "chanbin": int(chanbin),
        "timebin_s": float(timebin),
        "subtables_linked": extra,
        "seconds": round(time.perf_counter() - started, 3),
    }


def _block(t, w, rows, row_starts, out0, column, chan_starts, has_ws, with_ws, avg):
    n = len(row_starts)
    read_col = _block_reader(t, rows)
    read_starts = (
        read_col if len(row_starts) == len(rows) else _block_reader(t, rows[row_starts])
    )
    data = read_col(column)
    flag = read_col("FLAG")
    put = {c: read_starts(c) for c in INT_COLUMNS}
    scal = {
        c: read_col(c)
        for c in ("TIME", "INTERVAL", "EXPOSURE", "TIME_CENTROID", "UVW", "FLAG_ROW")
    }
    if not avg:
        put.update({c: scal[c] for c in ("TIME", "INTERVAL", "EXPOSURE",
                                          "TIME_CENTROID", "UVW", "FLAG_ROW")})  # fmt: skip
        put["DATA"] = data
        put["FLAG"] = flag
        put["WEIGHT"] = read_col("WEIGHT")
        put["SIGMA"] = read_col("SIGMA")
        if has_ws:
            put["WEIGHT_SPECTRUM"] = read_col("WEIGHT_SPECTRUM")
    else:
        weight = _weights(t, rows, flag.shape, has_ws, _read=read_col)
        d, f, ws = average(
            data.astype(np.complex128), flag, weight, row_starts, chan_starts
        )
        put["DATA"] = d.astype(data.dtype)
        put["FLAG"] = f
        put["WEIGHT_SPECTRUM"] = ws.astype(np.float32)
        rw = _row_weight(ws, f)
        put["WEIGHT"] = rw.astype(np.float32)
        with np.errstate(divide="ignore"):
            put["SIGMA"] = np.where(rw > 0, 1 / np.sqrt(rw), 0).astype(np.float32)
        tm, iv = scal["TIME"], scal["INTERVAL"]
        lo = np.minimum.reduceat(tm - iv / 2, row_starts)
        hi = np.maximum.reduceat(tm + iv / 2, row_starts)
        put["TIME"] = (lo + hi) / 2
        put["INTERVAL"] = hi - lo
        put["EXPOSURE"] = np.add.reduceat(scal["EXPOSURE"], row_starts)
        counts = np.diff(np.r_[row_starts, len(rows)])
        put["TIME_CENTROID"] = (
            np.add.reduceat(scal["TIME_CENTROID"], row_starts) / counts
        )
        rw_in = np.where(flag, 0.0, weight).sum((1, 2))
        srw = np.add.reduceat(rw_in, row_starts)
        uvw_w = (
            np.add.reduceat(scal["UVW"] * rw_in[:, None], row_starts)
            / np.where(srw > 0, srw, 1)[:, None]
        )
        uvw_m = np.add.reduceat(scal["UVW"], row_starts) / counts[:, None]
        put["UVW"] = np.where((srw > 0)[:, None], uvw_w, uvw_m)
        put["FLAG_ROW"] = f.all((1, 2))
    for name, values in put.items():
        if name == "WEIGHT_SPECTRUM" and not with_ws:
            continue
        w.putcol(name, np.ascontiguousarray(values), startrow=out0, nrow=n)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="snel split",
        description="Select and average a Measurement Set into a new one, as "
        "CASA's split and mstransform (issue #363). Subtables are copied, ids "
        "are kept (CASA's reindex=False).",
    )
    parser.add_argument("ms", help="the input Measurement Set (read only)")
    parser.add_argument("out", help="the new Measurement Set")
    parser.add_argument("--field", help="FIELD names or ids, comma-separated")
    parser.add_argument("--scan", help="scans, CASA's syntax: 1,3~5 or >10")
    parser.add_argument(
        "--datacolumn",
        default="data",
        choices=sorted(COLUMNS),
        help="the visibilities written as DATA (default data)",
    )
    parser.add_argument(
        "--chanbin", type=int, default=1, help="channels averaged (default 1)"
    )
    parser.add_argument(
        "--timebin",
        type=float,
        default=0.0,
        help="seconds averaged, within scans (default 0: none)",
    )
    parser.add_argument("--overwrite", action="store_true", help="replace OUT")
    args = parser.parse_args(argv)
    try:
        summary = split(
            args.ms,
            args.out,
            field=args.field,
            scan=args.scan,
            datacolumn=args.datacolumn,
            chanbin=args.chanbin,
            timebin=args.timebin,
            overwrite=args.overwrite,
        )
    except (SplitError, OSError) as exc:
        print(f"snel split: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    print(
        f"{summary['out']}: {summary['rows_out']} rows of {summary['channels_out']} "
        f"channels from {summary['rows_selected']} rows of "
        f"{summary['channels_in']} ({summary['datacolumn']}), "
        f"{summary['seconds']} s"
    )
    return summary


if __name__ == "__main__":
    main()
