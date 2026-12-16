import numpy as np
from casacore import tables as ct

t = ct.table("avg.ms", ack=False)
sc = t.getcol("SCAN_NUMBER")
r = np.flatnonzero(sc == 9)
s = t.getcol("SIGMA", r[0], len(r))
w = t.getcol("WEIGHT", r[0], len(r))
for n, v in (("SIGMA", s), ("WEIGHT", w)):
    p = v[:, [0, 3]]
    print(
        n,
        "nan",
        np.isnan(p).sum(),
        "inf",
        np.isinf(p).sum(),
        "zero",
        (p == 0).mean(),
        "min",
        np.nanmin(p),
        "max",
        np.nanmax(p),
        "med",
        np.nanmedian(p),
    )
ws = t.getcol("WEIGHT_SPECTRUM", r[0], 20000)
print("WS nan", np.isnan(ws).sum(), "inf", np.isinf(ws).sum(), "max", np.nanmax(ws))
d = t.getcol("DATA", r[0], 20000)
print("DATA nonfinite", (~np.isfinite(d)).sum())
