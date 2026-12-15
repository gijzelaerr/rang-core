# SPDX-License-Identifier: MIT
"""Issue #185, S band: where rang's flag stage and Tricolour 0.2.1 differ on
one scan of an as-converted S-band development MS, and at which strategy step
(research/host-185-167.md section 2).

Runs inside the Tricolour oracle image (`rang-tricolour:0.2.1-e1`, NumPy
2.0.2) with a rang wheel built from main on PYTHONPATH, so both flaggers see
the same DATA and input FLAG, read once:

    python sband185.py MS SCAN STRATEGY OUT.json [--block NBL] [--threads N]

The MS is opened read-only; nothing is written to it. For each block of NBL
baselines (Tricolour's baseline order) on the scan's whole time grid:

- rang's `core_flag.flag_rows`, as the flag stage's `_flag_kernel` calls it
  (`flag.write: or`), with the strategy as frozen (`float64`) and with
  `transform_precision: complex64` on every `uvcontsub_flagger` step;
- Tricolour's own strategy executor (`e2_flagprobe_tricolour.py`'s copy of
  `StrategyExecutor.apply_strategies`) on its own packing of the same rows,
  as `tricolour -fs polarisation -dc DATA`.

Cells are (row, channel), flagged when any correlation is (gate 3a's count).
For every baseline with a differing cell, both flaggers run again on that
baseline alone with every step kept, and the first step whose window flags
differ is recorded, with the per-step counts.
"""

import argparse
import json
import time
from pathlib import Path

import dask
import dask.array as da
import numpy as np
from casacore.tables import table
from rang import core_flag
from tricolour.apps.tricolour.app import load_config
from tricolour.dask_wrappers import (
    apply_static_mask,
    flag_autos,
    flag_nans_and_zeros,
    polarised_intensity,
    sum_threshold_flagger,
    uvcontsub_flagger,
)
from tricolour.mask import collect_masks, load_mask
from tricolour.packing import pack_data, unique_baselines, unpack_data
from tricolour.stokes import stokes_corr_map


def tricolour_steps(
    flag_w, vis_w, ubl, antspos, chan_freq, chan_width, masks, strategies
):
    """strat_executor.StrategyExecutor.apply_strategies, every step kept
    (research/results/e2-acceptance-scripts/e2_flagprobe_tricolour.py)."""
    original = flag_w.copy()
    stages = []
    for strategy in strategies:
        task = strategy["task"]
        kw = strategy.get("kwargs", {})
        if task == "sum_threshold":
            flag_w = da.logical_or(sum_threshold_flagger(vis_w, flag_w, **kw), flag_w)
        elif task == "uvcontsub_flagger":
            flag_w = uvcontsub_flagger(vis_w, flag_w, **kw)
        elif task == "flag_autos":
            flag_w = da.logical_or(flag_autos(flag_w, ubl), flag_w)
        elif task == "combine_with_input_flags":
            flag_w = da.logical_or(flag_w, original)
        elif task == "unflag":
            flag_w = da.zeros_like(flag_w)
        elif task == "flag_nans_zeros":
            flag_w = flag_nans_and_zeros(vis_w, flag_w)
        elif task == "apply_static_mask":
            new = apply_static_mask(
                flag_w, ubl, antspos, masks, chan_freq, chan_width, **kw
            )
            flag_w = (
                da.logical_or(new, flag_w)
                if kw["accumulation_mode"].strip() == "or"
                else new
            )
        else:
            raise ValueError(task)
        flag_w = flag_w.persist()
        stages.append(flag_w)
    return flag_w, stages


def run_tricolour(data, flag, a1, a2, times, meta, strategies, keep_stages):
    """Row flags (row, chan) and, with keep_stages, the window flags after
    each step (step, bl, time, chan) and the window intensity."""
    chunks = 20000
    vis = da.from_array(data, chunks=(chunks, -1, -1))
    flags = da.from_array(flag, chunks=(chunks, -1, -1))
    antenna1 = da.from_array(a1, chunks=chunks)
    antenna2 = da.from_array(a2, chunks=chunks)
    tim = da.from_array(times, chunks=chunks)
    smap = stokes_corr_map(meta["corr_type"].tolist())
    vis = polarised_intensity(vis, tuple(v for k, v in smap.items() if k != "I"))
    flags = da.any(flags, axis=2, keepdims=True)
    ubl = unique_baselines(antenna1, antenna2)
    utime, time_inv = da.unique(tim, return_inverse=True)
    utime, ubl = dask.compute(utime, ubl)
    ubl = ubl.view(np.int32).reshape(-1, 2)
    ubl = np.concatenate(
        [np.arange(ubl.shape[0], dtype=ubl.dtype)[:, None], ubl], axis=1
    )
    ubl_d = da.from_array(ubl, chunks=(16, 3))
    vis_w, flag_w = pack_data(
        time_inv, ubl_d, antenna1, antenna2, vis, flags, utime.shape[0]
    )
    final, stages = tricolour_steps(
        flag_w, vis_w, ubl_d, meta["antenna_position"], meta["chan_freq"],
        meta["chan_width"], meta["masks"], strategies,
    )  # fmt: skip
    unpacked = unpack_data(antenna1, antenna2, time_inv, ubl_d, final)
    rows = (da.sum(unpacked, axis=2, keepdims=True) > 0)[..., 0].compute()
    out = {"rows": np.asarray(rows, bool), "ubl": ubl[:, 1:]}
    if keep_stages:
        out["stages"] = np.stack([np.asarray(s[:, 0].compute(), bool) for s in stages])
        out["intensity"] = np.asarray(vis_w[:, 0].compute())
    return out


def run_rang(data, flag, a1, a2, times, meta, strategies, keep_stages):
    res = core_flag.flag_rows(
        data, flag, a1, a2, times, meta["antenna_position"], meta["chan_freq"],
        meta["chan_width"], meta["corr_type"], strategies, masks=meta["rang_masks"],
        want_intensity=keep_stages, want_stages=keep_stages, time_grid=meta["time_grid"],
    )  # fmt: skip
    out = {"rows": (flag | res["flags"]).any(-1), "ubl": res["ubl"]}
    if keep_stages:
        out["stages"] = np.stack([np.asarray(v[:, 0]) for v in res["stages"].values()])
        out["intensity"] = np.asarray(res["intensity"][:, 0])
    return out


def with_precision(strategies, precision):
    out = []
    for s in strategies:
        s = {**s, "kwargs": dict(s.get("kwargs", {}))}
        if s["task"] == "uvcontsub_flagger":
            s["kwargs"]["transform_precision"] = precision
        out.append(s)
    return out


def read_rows(t, start, nrow, select, chunk=4096):
    """DATA and FLAG of the selected rows of [start, start + nrow)."""
    idx = np.flatnonzero(select)
    nchan, ncorr = t.getcell("DATA", start).shape
    data = np.empty((len(idx), nchan, ncorr), np.complex64)
    flag = np.empty((len(idx), nchan, ncorr), bool)
    k = 0
    for s in range(0, nrow, chunk):
        n = min(chunk, nrow - s)
        m = select[s : s + n]
        if not m.any():
            continue
        c = int(m.sum())
        data[k : k + c] = t.getcol("DATA", start + s, n)[m]
        flag[k : k + c] = t.getcol("FLAG", start + s, n)[m]
        k += c
    assert k == len(idx)
    return data, flag


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ms")
    ap.add_argument("scan", type=int)
    ap.add_argument("strategy")
    ap.add_argument("out")
    ap.add_argument("--block", type=int, default=256)
    ap.add_argument("--threads", type=int, default=8)
    args = ap.parse_args()
    dask.config.set(scheduler="threads", num_workers=args.threads)
    t0 = time.perf_counter()
    text = Path(args.strategy).read_text(encoding="utf-8")
    rang64 = core_flag.parse_strategy(text)
    rangc64 = with_precision(rang64, "complex64")
    tri_strategies = load_config(args.strategy)["strategies"]
    t = table(args.ms, ack=False, readonly=True)
    scans = t.getcol("SCAN_NUMBER")
    rows = np.flatnonzero(scans == args.scan)
    start, nrow = int(rows[0]), len(rows)
    assert rows[-1] - rows[0] + 1 == nrow, "scan rows are not contiguous"
    col = {
        n: t.getcol(n, start, nrow)
        for n in ("ANTENNA1", "ANTENNA2", "TIME", "FIELD_ID", "DATA_DESC_ID")
    }
    assert (
        len(np.unique(col["FIELD_ID"])) == 1
        and len(np.unique(col["DATA_DESC_ID"])) == 1
    )
    spw = table(args.ms + "::SPECTRAL_WINDOW", ack=False)
    meta = {
        "antenna_position": table(args.ms + "::ANTENNA", ack=False).getcol("POSITION"),
        "chan_freq": spw.getcol("CHAN_FREQ")[0],
        "chan_width": spw.getcol("CHAN_WIDTH")[0],
        "corr_type": table(args.ms + "::POLARIZATION", ack=False).getcol("CORR_TYPE")[
            0
        ],
        "masks": [load_mask(fn, dilate=False) for fn in collect_masks()],
        "rang_masks": [
            core_flag.load_static_mask(p) for p in core_flag.static_mask_files()
        ],
        "time_grid": np.unique(col["TIME"]),
    }
    ubl = core_flag.unique_baselines(col["ANTENNA1"], col["ANTENNA2"])
    lookup = {(int(a), int(b)): k for k, (a, b) in enumerate(ubl)}
    bl_of_row = np.array(
        [lookup[(int(a), int(b))] for a, b in zip(col["ANTENNA1"], col["ANTENNA2"])]
    )
    report = {
        "ms": args.ms, "scan": args.scan, "rows": nrow, "baselines": len(ubl),
        "times": len(meta["time_grid"]), "channels": len(meta["chan_freq"]),
        "field_id": int(col["FIELD_ID"][0]), "numpy": np.__version__,
        "strategy": args.strategy, "block": args.block,
        "arms": {a: {"cells_differ": 0, "rang_only": 0, "tricolour_only": 0} for a in ("float64", "complex64")},
        "cells": 0, "flagged": {"tricolour": 0, "float64": 0, "complex64": 0},
        "baselines_differ": [],
    }  # fmt: skip
    for b0 in range(0, len(ubl), args.block):
        sel = (bl_of_row >= b0) & (bl_of_row < b0 + args.block)
        data, flag = read_rows(t, start, nrow, sel)
        a1, a2, tm = col["ANTENNA1"][sel], col["ANTENNA2"][sel], col["TIME"][sel]
        tri = run_tricolour(data, flag, a1, a2, tm, meta, tri_strategies, False)["rows"]
        got = {
            "float64": run_rang(data, flag, a1, a2, tm, meta, rang64, False)["rows"],
            "complex64": run_rang(data, flag, a1, a2, tm, meta, rangc64, False)["rows"],
        }
        report["cells"] += int(tri.size)
        report["flagged"]["tricolour"] += int(tri.sum())
        blk = bl_of_row[sel]
        bad = set()
        for arm, g in got.items():
            r = report["arms"][arm]
            d = g != tri
            r["cells_differ"] += int(d.sum())
            r["rang_only"] += int((g & ~tri).sum())
            r["tricolour_only"] += int((~g & tri).sum())
            report["flagged"][arm] += int(g.sum())
            bad |= set(np.unique(blk[d.any(-1)]).tolist())
        for b in sorted(bad):
            one = sel.copy()
            one[sel] = blk == b
            rr = np.flatnonzero(blk == b)
            od, of = data[rr], flag[rr]
            oa1, oa2, ot = a1[rr], a2[rr], tm[rr]
            tri1 = run_tricolour(od, of, oa1, oa2, ot, meta, tri_strategies, True)
            entry = {
                "a1": int(ubl[b][0]), "a2": int(ubl[b][1]), "rows": len(rr),
                "single_equals_block_tricolour": bool((tri1["rows"] == tri[rr]).all()),
            }  # fmt: skip
            for arm, strat in (("float64", rang64), ("complex64", rangc64)):
                g1 = run_rang(od, of, oa1, oa2, ot, meta, strat, True)
                st_r, st_t = g1["stages"][:, 0], tri1["stages"][:, 0]
                per_step = [int((x != y).sum()) for x, y in zip(st_r, st_t)]
                first = next((k for k, n in enumerate(per_step) if n), None)
                d = got[arm][rr] != tri[rr]
                cells = np.argwhere(d)
                tidx = (
                    np.searchsorted(meta["time_grid"], ot[cells[:, 0]])
                    if len(cells)
                    else []
                )
                entry[arm] = {
                    "cells_differ": int(d.sum()),
                    "rang_only": int((got[arm][rr] & ~tri[rr]).sum()),
                    "tricolour_only": int((~got[arm][rr] & tri[rr]).sum()),
                    "single_equals_block": bool((g1["rows"] == got[arm][rr]).all()),
                    "intensity_equal": bool(np.array_equal(g1["intensity"][0].view(np.uint64), tri1["intensity"][0].view(np.uint64))),
                    "per_step_window_cells_differ": dict(zip([f"{k:02d}-{s['task']}" for k, s in enumerate(strat)], per_step)),
                    "first_step_differ": None if first is None else f"{first:02d}-{strat[first]['task']}",
                    "channels": sorted({int(c) for c in cells[:, 1]}) if len(cells) else [],
                    "times": sorted({int(x) for x in tidx}),
                }  # fmt: skip
            report["baselines_differ"].append(entry)
            print(json.dumps({k: v for k, v in entry.items() if k not in ("float64", "complex64")}),
                  entry["float64"]["cells_differ"], entry["float64"]["first_step_differ"],
                  entry["complex64"]["cells_differ"], entry["complex64"]["first_step_differ"], flush=True)  # fmt: skip
        print(
            f"block {b0}: {report['arms']} {time.perf_counter() - t0:.0f} s", flush=True
        )
        del data, flag
    report["seconds"] = time.perf_counter() - t0
    with open(args.out, "w") as fh:
        json.dump(report, fh, indent=1)
    print(json.dumps(report["arms"]), report["seconds"])


if __name__ == "__main__":
    main()
