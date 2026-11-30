import sys

import numpy as np
from rang.core_ms import open_table

ms = sys.argv[1]
t = open_table(ms)
f = t.getcol("FIELD_ID")
sc = t.getcol("SCAN_NUMBER")
sel = np.flatnonzero(f == 2)
a1 = t.getcol("ANTENNA1")[sel]
a2 = t.getcol("ANTENNA2")[sel]
s = sc[sel]
tm = t.getcol("TIME")[sel]
d = t.getcol("DATA")[sel]
fl = t.getcol("FLAG")[sel]
uvw = t.getcol("UVW")[sel]
print("scans of field 2", np.unique(s), "rows", len(sel))
for scan in np.unique(s):
    r = (s == scan) & (a1 != a2)
    print(
        f"scan {scan}: times {np.unique(tm[r]).size}, t0 {tm[r].min():.1f} t1 {tm[r].max():.1f}, rows {r.sum()}, flagged {fl[r].mean():.3f}"
    )
    for c in (0, 3):
        v = np.where(fl[r][..., c], 0, d[r][..., c])
        # per baseline: sum over time and channel
        key = a1[r] * 100 + a2[r]
        ub, inv = np.unique(key, return_inverse=True)
        num = np.zeros(len(ub), complex)
        den = np.zeros(len(ub))
        numt = np.zeros((len(ub), v.shape[1]), complex)
        dent = np.zeros((len(ub), v.shape[1]))
        np.add.at(numt, inv, v)
        np.add.at(dent, inv, np.abs(v))
        cf = np.abs(numt.sum(1)) / np.maximum(dent.sum(1), 1e-30)  # time+freq coherence
        ct = (np.abs(numt).sum(1)) / np.maximum(
            dent.sum(1), 1e-30
        )  # time coherence per channel, summed
        good = dent.sum(1) > 0
        print(
            f"  corr {c}: baselines {good.sum()}: coherence time+freq median {np.median(cf[good]):.3f} p10 {np.percentile(cf[good], 10):.3f}; time-only {np.median(ct[good]):.3f}"
        )
