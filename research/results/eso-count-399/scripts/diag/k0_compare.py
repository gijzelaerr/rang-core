import sys

import numpy as np
from casacore import tables as ct

for p in sys.argv[1:]:
    t = ct.table(p, ack=False)
    print(p, t.nrows())
    for c in ("FPARAM", "PARAMERR", "SNR", "WEIGHT", "FLAG", "TIME", "INTERVAL"):
        v = t.getcol(c)
        print(
            " ",
            c,
            v.shape,
            "nan",
            np.isnan(v).sum() if v.dtype.kind == "f" else "-",
            "min",
            v.min(),
            "max",
            v.max(),
        )
    print(" kw", t.getkeywords().keys())
    s = ct.table(p + "/SPECTRAL_WINDOW", ack=False)
    print(" spw nchan", s.getcol("NUM_CHAN"), s.getcol("CHAN_FREQ").shape)
