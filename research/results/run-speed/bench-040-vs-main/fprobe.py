"""Per-antenna flag fractions of the secondary (field 2) in a kept dev-smoke MS,
against the F / Gsec solution flags. argv: MS RUN_DIR"""
import sys

import numpy as np
from rang.core_ms import open_table
from rang.formats import caltable

ms, run = sys.argv[1], sys.argv[2]
t = open_table(ms)
field = t.getcol("FIELD_ID")
scan = t.getcol("SCAN_NUMBER")
a1, a2 = t.getcol("ANTENNA1"), t.getcol("ANTENNA2")
flag = t.getcol("FLAG")  # rows, chan, corr
print("FLAG", flag.shape)
for f in np.unique(field):
    s = field == f
    print(f"field {f}: rows {s.sum()}, flagged {flag[s].mean():.3f}")
nant = int(max(a1.max(), a2.max())) + 1
for sc in (3, 5):
    s = (field == 2) & (scan == sc) & (a1 != a2)
    fa = np.zeros(nant)
    for a in range(nant):
        r = s & ((a1 == a) | (a2 == a))
        fa[a] = flag[r].mean() if r.any() else 1.0
    print(f"scan {sc}: per-antenna flagged fraction: min {fa.min():.3f} median {np.median(fa):.3f} max {fa.max():.3f};"
          f" >0.95: {(fa > 0.95).sum()}, >0.99: {(fa > 0.99).sum()}, ==1: {(fa >= 1).sum()}")
    # fraction flagged per channel on this scan
    fc = flag[s].mean(axis=(0, 2))
    print(f"   channels fully flagged: {(fc >= 1).sum()} of {fc.size}; >0.9: {(fc > 0.9).sum()}")
    np.save(f"{run}/../fa-scan{sc}.npy", fa)
for name in ("Gsec", "F"):
    ct = caltable.read(f"{run}/calibrate/{name}")
    fl = np.asarray(ct.flags)
    fid = ct.column("FIELD_ID")
    ant = ct.column("ANTENNA1")
    tm = ct.column("TIME")
    s = fid == 2
    times = np.unique(tm[s])
    for i, tt in enumerate(times):
        r = s & (tm == tt)
        bad = ant[r][fl[r].reshape(r.sum(), -1).all(1)]
        print(f"{name} field 2 interval {i}: {len(bad)} of {r.sum()} antennas flagged: {sorted(bad.tolist())}")
