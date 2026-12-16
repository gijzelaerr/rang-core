import sys

import numpy as np
from casacore import tables as ct

for ms in sys.argv[1:]:
    t = ct.table(ms, ack=False)
    print(ms, t.colnames())
    r0 = 0
    w = t.getcol("WEIGHT_SPECTRUM", 2000, 200)
    f = t.getcol("FLAG", 2000, 200)
    d = t.getcol("DATA", 2000, 200)
    print(" WS mean per corr", w.mean((0, 1)), "zero frac", (w == 0).mean((0, 1)))
    print(" W", t.getcol("WEIGHT", 2000, 3))
    print(" flag per corr", f.mean((0, 1)), "|d| med", np.median(np.abs(d[~f])))
    print(" sigma", t.getcol("SIGMA", 2000, 2))
