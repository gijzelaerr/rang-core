"""Scorer's composite (e2avg_common.composite semantics), per time, low memory."""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, "/home/gijs/Worktrees/rang/uhf-gate/python")
from rang import cal_apply, core_ms
from rang.formats import caltable

R = "/home/gijs/rang-data/outputs/uhf-gate-20261126/D/R"
MS = "/home/gijs/rang-data/outputs/uhf-gate-20261126/D/1752418159.ms"
which = sys.argv[1]  # fcal or gcal
with core_ms.open_table(MS) as t:
    c = {
        n: t.getcol(n)
        for n in ("TIME", "ANTENNA1", "ANTENNA2", "FIELD_ID", "SCAN_NUMBER")
    }
with core_ms.open_table(MS + "/SPECTRAL_WINDOW") as t:
    freq = t.getcol("CHAN_FREQ")[0]
with core_ms.open_table(MS + "/FIELD") as t:
    names = [str(n) for n in t.getcol("NAME")]
fcal, gcal = names.index("J1939-6342"), names.index("J1609+2641")
if which == "fcal":
    fid, terms, tf, step = fcal, ("K", "G", "B"), [cal_apply.POOLED] * 3, 8
else:
    fid, terms, tf, step = (
        gcal,
        ("K", "F", "B"),
        [fcal, gcal, fcal],
        int(sys.argv[2]) if len(sys.argv) > 2 else 8,
    )
rt = [caltable.read(f"{R}/rang-run/calibrate/{n}") for n in terms]
ct = [caltable.read(f"{R}/casa/tables/{n}") for n in terms]
rows = (c["FIELD_ID"] == fid) & (c["ANTENNA1"] != c["ANTENNA2"])
times = np.unique(c["TIME"][rows])[::step]
edges = np.logspace(-9, 1, 2001)
hist = np.zeros(edges.size + 1, np.int64)
per = []
nchan = len(freq)
chan_med = np.zeros((nchan,))
chan_n = np.zeros(nchan)
for t0 in times:
    m = rows & (c["TIME"] == t0)
    n = int(m.sum())
    ones = np.zeros((n, nchan, 4), np.complex64)
    ones[..., 0] = ones[..., 3] = 1
    args = (
        np.zeros(ones.shape, bool),
        c["TIME"][m],
        c["ANTENNA1"][m],
        c["ANTENNA2"][m],
        freq,
    )
    va, fa = cal_apply.apply(
        ones, *args, rt, interp="linear", direction="corrupt", table_fields=tf
    )
    vb, fb = cal_apply.apply(
        ones.copy(), *args, ct, interp="linear", direction="corrupt", table_fields=tf
    )
    a = va[..., (0, 3)].astype(np.complex128)
    b = vb[..., (0, 3)].astype(np.complex128)
    ok = ~fa[..., (0, 3)] & ~fb[..., (0, 3)] & (np.abs(b) > 0)
    rel = np.where(ok, np.abs(a - b) / np.where(np.abs(b) > 0, np.abs(b), 1), np.nan)
    x = rel[ok]
    hist += np.bincount(np.searchsorted(edges, x), minlength=edges.size + 1)
    chan_med += np.nansum(rel, axis=(0, 2))
    chan_n += ok.sum(axis=(0, 2))
    scan = int(np.unique(c["SCAN_NUMBER"][m])[0])
    per.append(
        {
            "time": float(t0),
            "scan": scan,
            "n": int(x.size),
            "median": float(np.median(x)) if x.size else None,
            "p95": float(np.percentile(x, 95)) if x.size else None,
            "max": float(x.max()) if x.size else None,
        }
    )
    print(per[-1], flush=True)
cum = np.cumsum(hist) / hist.sum()
q = lambda p: float(edges[min(np.searchsorted(cum, p), edges.size - 1)])
res = {
    "which": which,
    "times": len(times),
    "cells": int(hist.sum()),
    "median~": q(0.5),
    "p95~": q(0.95),
    "per_time": per,
    "chan_mean_rel": (chan_med / np.maximum(chan_n, 1)).tolist(),
}
Path(f"comp3-{which}.json").write_text(json.dumps(res, indent=1))
print("TOTAL", which, res["times"], res["cells"], res["median~"], res["p95~"])
