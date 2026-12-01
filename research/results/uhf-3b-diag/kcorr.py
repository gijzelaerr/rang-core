import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, "/home/gijs/Worktrees/rang/uhf-gate/python")
from rang.formats import caltable

R = "/home/gijs/rang-data/outputs/uhf-gate-20261126/D/R"
d = np.load("k_diff.npy")  # (126, 2) rang - casa, rows: scan 1 then scan 10 (63 each)
a, b = d[:63], d[63:]
for p in range(2):
    m = np.ones(63, bool)
    m[21] = False
    print(
        f"pol {p}: corr(scan1, scan10) {np.corrcoef(a[m, p], b[m, p])[0, 1]:.3f}; common offset (median over antennas) s1 {np.median(a[m, p]):+.4f} s10 {np.median(b[m, p]):+.4f}; "
        f"|d - offset| median {np.median(np.abs(np.r_[a[m, p] - np.median(a[m, p]), b[m, p] - np.median(b[m, p])])):.4f} p95 {np.percentile(np.abs(np.r_[a[m, p] - np.median(a[m, p]), b[m, p] - np.median(b[m, p])]), 95):.4f}; "
        f"|scan1 - scan10| of d median {np.median(np.abs(a[m, p] - b[m, p])):.4f}"
    )
x = np.abs(
    np.r_[
        a - np.median(a[np.arange(63) != 21], 0),
        b - np.median(b[np.arange(63) != 21], 0),
    ]
)
x = np.delete(x, [21, 84], axis=0)
print(
    "all, offset removed per scan and pol: median",
    np.median(x),
    "p95",
    np.percentile(x, 95),
    "n",
    x.size,
)
g = json.loads(Path("comp3-gcal.json").read_text())
kr = caltable.read(f"{R}/rang-run/calibrate/B")
t1, t2 = np.unique(np.round(kr.column("TIME"), 3))
print("rang B times", t1, t2)
for p in g["per_time"]:
    f = (p["time"] - t1) / (t2 - t1)
    print(
        f"  gcal t frac {f:+.3f} scan {p['scan']} median {p['median']:.5f} p95 {p['p95']:.4f}"
    )
