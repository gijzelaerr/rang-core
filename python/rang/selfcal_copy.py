# SPDX-License-Identifier: MIT
"""The averaged copy that selfcal's rounds run on (P4,
research/selfcal-strategy.md): rows of a Measurement Set, channels averaged
by a factor, written once by rang's own table writer (`rang.core_ms_write`).

The average is the dev-fixtures convention (tools/dev_fixtures.py): over each
group of `factor` adjacent channels and each correlation, the unit-weight mean
of the unflagged channels; a group with none unflagged is flagged and holds
the plain mean. WEIGHT_SPECTRUM is the number of unflagged channels in the
group, WEIGHT its mean over channels and SIGMA 1/sqrt(WEIGHT) (0 where WEIGHT
is 0). The channel frequency is the group's mean and the width its sum (a
last, smaller group is averaged over what it holds). Imaged with these
weights, an averaged cell weighs as gemclean's own `-average-channels` of unit
weights (`gemclean/spectral.rs` `average_channels`: weights summed).

The copy holds DATA and the input column (the same averaged values), FLAG,
WEIGHT_SPECTRUM, WEIGHT, SIGMA and the scalar columns of the rows, in their
order; every subtable of the source is copied, SPECTRAL_WINDOW with the
averaged channels.
"""

import shutil
import time
from pathlib import Path

import numpy as np

from . import core_ms, core_ms_write

SCALARS = (
    "ANTENNA1",
    "ANTENNA2",
    "ARRAY_ID",
    "DATA_DESC_ID",
    "EXPOSURE",
    "FEED1",
    "FEED2",
    "FIELD_ID",
    "FLAG_ROW",
    "INTERVAL",
    "OBSERVATION_ID",
    "PROCESSOR_ID",
    "SCAN_NUMBER",
    "STATE_ID",
    "TIME",
    "TIME_CENTROID",
    "UVW",
)


def groups(nchan, factor):
    """(start, stop) of each channel group."""
    return [(a, min(a + factor, nchan)) for a in range(0, nchan, factor)]


def average(data, flag, factor):
    """(rows, nchan, ncorr) data and flags averaged by `factor` channels:
    (data complex64, flag, weight spectrum float32); see the module."""
    nrow, nchan, ncorr = data.shape
    spans = groups(nchan, factor)
    out = np.empty((nrow, len(spans), ncorr), np.complex64)
    out_flag = np.empty((nrow, len(spans), ncorr), bool)
    out_w = np.empty((nrow, len(spans), ncorr), np.float32)
    for g, (a, b) in enumerate(spans):
        d = data[:, a:b].astype(np.complex128)
        w = (~flag[:, a:b]).astype(np.float64)
        sw = w.sum(axis=1)
        with np.errstate(invalid="ignore", divide="ignore"):
            good = (w * d).sum(axis=1) / sw
        out[:, g] = np.where(sw > 0, good, d.mean(axis=1))
        out_flag[:, g] = sw <= 0
        out_w[:, g] = sw
    return out, out_flag, out_w


def _subtables(ms):
    """Names of the subtables in `ms` (directories holding a table.dat)."""
    return sorted(
        p.name for p in Path(ms).iterdir() if p.is_dir() and (p / "table.dat").is_file()
    )


def write(ms, out, rows, column, factor, chunk_rows=None):
    """Write the copy of `rows` (MS row numbers, ascending) of `ms` to `out`
    with `column` (and DATA) averaged by `factor` channels. Returns a record:
    rows, channels, factor, the source and the wall time."""
    started = time.perf_counter()
    ms, out = Path(ms), Path(out)
    if out.exists():
        raise FileExistsError(f"{out} exists")
    rows = np.asarray(rows, np.int64)
    if not len(rows) or np.any(np.diff(rows) <= 0):
        raise ValueError("rows must be ascending, distinct and not empty")
    src = core_ms.open_table(ms)
    try:
        cell = src.getcol(column, 0, 1).shape[1:]
        nchan, ncorr = int(cell[0]), int(cell[1])
        nout = len(groups(nchan, factor))
        with core_ms.open_table(ms / "SPECTRAL_WINDOW") as sw:
            if sw.nrows != 1:
                raise ValueError("the averaged copy needs a single-window MS")
            freq = np.asarray(sw.getcol("CHAN_FREQ")[0], np.float64)
            width = np.asarray(sw.getcol("CHAN_WIDTH")[0], np.float64)
        spans = groups(nchan, factor)
        rows_per_tile = max(1, 32768 // (nout * ncorr))
        columns = ["DATA"] + ([column] if column != "DATA" else [])
        desc = [
            core_ms_write.makearrcoldesc(
                c, 0j, shape=[nout, ncorr], valuetype="complex"
            )
            for c in columns
        ]
        desc += [
            core_ms_write.makearrcoldesc(
                "WEIGHT_SPECTRUM", 0.0, shape=[nout, ncorr], valuetype="float"
            ),
            core_ms_write.makearrcoldesc("FLAG", False, shape=[nout, ncorr]),
            core_ms_write.makearrcoldesc(
                "WEIGHT", 0.0, shape=[ncorr], valuetype="float"
            ),
            core_ms_write.makearrcoldesc(
                "SIGMA", 0.0, shape=[ncorr], valuetype="float"
            ),
        ]
        dminfo = {}
        for i, (name, scale) in enumerate(
            [(c, 1) for c in columns] + [("WEIGHT_SPECTRUM", 1), ("FLAG", 8)]
        ):
            dminfo[f"*{i + 1}"] = {
                "TYPE": "TiledColumnStMan",
                "NAME": f"Tiled_{name}",
                "COLUMNS": [name],
                "SPEC": {"DEFAULTTILESHAPE": [ncorr, nout, rows_per_tile * scale]},
            }
        t = core_ms_write.default_ms(str(out), desc, dminfo)
        try:
            t.addrows(len(rows))
            step = int(chunk_rows or max(1, (1 << 27) // (nchan * ncorr * 8)))
            for o in range(0, len(rows), step):
                sel = rows[o : o + step]
                n = len(sel)
                for name in SCALARS:
                    t.putcol(
                        name, np.ascontiguousarray(src.getcol_rows(name, sel)), o, n
                    )
                data = np.asarray(src.getcol_rows(column, sel))
                flag = np.asarray(src.getcol_rows("FLAG", sel), bool)
                avg, f_out, ws = average(data, flag, factor)
                for c in columns:
                    t.putcol(c, avg, o, n)
                t.putcol("FLAG", f_out, o, n)
                t.putcol("WEIGHT_SPECTRUM", ws, o, n)
                wt = ws.mean(axis=1).astype(np.float32)
                t.putcol("WEIGHT", wt, o, n)
                with np.errstate(divide="ignore"):
                    sig = np.where(wt > 0, 1 / np.sqrt(wt), 0).astype(np.float32)
                t.putcol("SIGMA", sig, o, n)
        finally:
            t.close()
    finally:
        src.close()
    # The source's subtables, whole, in place of the empty defaults.
    for name in _subtables(ms):
        target = out / name
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(ms / name, target, ignore=shutil.ignore_patterns("table.lock"))
    with core_ms_write.open_table(out / "SPECTRAL_WINDOW", readonly=False) as sw:
        f2 = np.array([freq[a:b].mean() for a, b in spans])
        w2 = np.array([width[a:b].sum() for a, b in spans])
        sw.putcol("NUM_CHAN", np.array([nout], np.int32))
        for c, v in (
            ("CHAN_FREQ", f2),
            ("CHAN_WIDTH", w2),
            ("EFFECTIVE_BW", w2),
            ("RESOLUTION", w2),
        ):
            sw.putcell(c, 0, v)
    return {
        "ms": str(out),
        "source": str(ms),
        "column": column,
        "rows": len(rows),
        "channels": int(nout),
        "channels_source": int(nchan),
        "factor": int(factor),
        "wall_seconds": time.perf_counter() - started,
    }
