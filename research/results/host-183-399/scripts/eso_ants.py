"""#399 read: antennas of an ESO 137-006 MS, and those with every cross-correlation cell flagged, per field."""

import json
import sys
import time

import numpy as np
from casacore import tables as ct

ms, out = sys.argv[1], sys.argv[2]
t0 = time.time()
t = ct.table(ms, readonly=True, ack=False, lockoptions="autonoread")
ant = ct.table(ms + "/ANTENNA", readonly=True, ack=False)
names = list(ant.getcol("NAME"))
fld = list(ct.table(ms + "/FIELD", readonly=True, ack=False).getcol("NAME"))
a1 = t.getcol("ANTENNA1")
a2 = t.getcol("ANTENNA2")
fi = t.getcol("FIELD_ID")
sc = t.getcol("SCAN_NUMBER")
frow = t.getcol("FLAG_ROW")
nant = len(names)
keys = sorted(set(zip(fi.tolist(), sc.tolist())))
cells = {k: np.zeros(nant) for k in keys}
flg = {k: np.zeros(nant) for k in keys}
step = 20000
for r in range(0, t.nrows(), step):
    n = min(step, t.nrows() - r)
    f = t.getcol("FLAG", r, n) | frow[r : r + n, None, None]
    per = f.reshape(n, -1)
    tot = per.shape[1]
    nf = per.sum(1)
    x1, x2, xf, xs = a1[r : r + n], a2[r : r + n], fi[r : r + n], sc[r : r + n]
    m = x1 != x2
    for k in keys:
        s = m & (xf == k[0]) & (xs == k[1])
        if not s.any():
            continue
        np.add.at(cells[k], x1[s], tot)
        np.add.at(cells[k], x2[s], tot)
        np.add.at(flg[k], x1[s], nf[s])
        np.add.at(flg[k], x2[s], nf[s])
res = {"ms": ms, "antenna_rows": nant, "fields": fld, "per_field_scan": []}
for k in keys:
    present = np.flatnonzero(cells[k] > 0)
    full = [names[i] for i in present if flg[k][i] == cells[k][i]]
    frac = float(flg[k].sum() / cells[k].sum())
    res["per_field_scan"].append(
        {
            "field": fld[k[0]],
            "scan": int(k[1]),
            "antennas_present": int(present.size),
            "fully_flagged": full,
            "n_fully_flagged": len(full),
            "flagged_fraction": frac,
        }
    )
res["seconds"] = round(time.time() - t0, 1)
with open(out, "w") as fh:
    json.dump(res, fh, indent=1)
print(json.dumps(res, indent=1))
