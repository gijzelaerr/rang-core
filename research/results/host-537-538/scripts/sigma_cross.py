import numpy as np
from casacore import tables as ct

t = ct.table("avg.ms", ack=False)
sc = t.getcol("SCAN_NUMBER")
for scan in (9, 10, 11):
    r = np.flatnonzero(sc == scan)
    s = t.getcol("SIGMA", r[0], len(r))
    w = t.getcol("WEIGHT", r[0], len(r))
    f = t.getcol("FLAG_ROW", r[0], len(r))
    for n, v in (("SIGMA", s), ("WEIGHT", w)):
        p = v[:, [1, 2]]
        print(
            scan,
            n,
            "cross",
            "zero",
            float((p == 0).mean()),
            "min",
            float(p.min()),
            "med",
            float(np.median(p)),
            "rows",
            len(r),
        )
