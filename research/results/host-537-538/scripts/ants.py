"""#399 read: per field and scan of an ESO 137-006 MS, the antennas present and the
flagged fraction of each antenna's cross-correlation cells (FLAG or FLAG_ROW).

    ants.py MS OUT.json LABEL [FLAGTABLE]

FLAGTABLE: read FLAG and FLAG_ROW from a flag version (MS.flagversions/flags.NAME)
instead of the MS.

Fully flagged: every cell; mostly flagged: at least MOSTLY of them (fixed before the
first read). From research/results/host-183-399's eso_ants.py (branch host-183-399)."""

import json
import sys
import time

import numpy as np
from casacore import tables as ct

MOSTLY = 0.90

ms, out, label = sys.argv[1], sys.argv[2], sys.argv[3]
flagtable = sys.argv[4] if len(sys.argv) > 4 else None
t0 = time.time()
t = ct.table(ms, readonly=True, ack=False, lockoptions="autonoread")
names = list(ct.table(ms + "/ANTENNA", readonly=True, ack=False).getcol("NAME"))
fld = list(ct.table(ms + "/FIELD", readonly=True, ack=False).getcol("NAME"))
a1 = t.getcol("ANTENNA1")
a2 = t.getcol("ANTENNA2")
fi = t.getcol("FIELD_ID")
sc = t.getcol("SCAN_NUMBER")
ft = ct.table(flagtable, readonly=True, ack=False) if flagtable else t
assert ft.nrows() == t.nrows()
frow = ft.getcol("FLAG_ROW")
nant = len(names)
keys = sorted(set(zip(fi.tolist(), sc.tolist())), key=lambda k: k[1])
cells = {k: np.zeros(nant) for k in keys}
flg = {k: np.zeros(nant) for k in keys}
step = 10000
for r in range(0, t.nrows(), step):
    n = min(step, t.nrows() - r)
    f = ft.getcol("FLAG", r, n) | frow[r : r + n, None, None]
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
res = {
    "label": label,
    "ms": ms,
    "flagtable": flagtable,
    "nchan": int(t.getcell("FLAG", 0).shape[0]),
    "antenna_rows": nant,
    "mostly": MOSTLY,
    "per_field_scan": [],
}
for k in keys:
    present = np.flatnonzero(cells[k] > 0)
    frac = {names[i]: float(flg[k][i] / cells[k][i]) for i in present}
    full = [a for a, v in frac.items() if v == 1.0]
    most = [a for a, v in frac.items() if MOSTLY <= v < 1.0]
    res["per_field_scan"].append(
        {
            "field": fld[k[0]],
            "scan": int(k[1]),
            "antennas_present": int(present.size),
            "fully_flagged": full,
            "mostly_flagged": most,
            "n_fully_flagged": len(full),
            "n_mostly_flagged": len(most),
            "flagged_fraction": float(flg[k].sum() / cells[k].sum()),
            "per_antenna": frac,
        }
    )
res["seconds"] = round(time.time() - t0, 1)
with open(out, "w") as fh:
    json.dump(res, fh, indent=1)
for e in res["per_field_scan"]:
    print(
        label,
        e["field"],
        e["scan"],
        e["antennas_present"],
        "full",
        e["n_fully_flagged"],
        e["fully_flagged"],
        "mostly",
        e["n_mostly_flagged"],
        e["mostly_flagged"],
        f"{e['flagged_fraction']:.4f}",
    )
