"""#399: WEIGHT and SIGMA of the split MS set to 1 in every row and correlation, the
values e2_convert.py / build-avg write (so the showcase's eso137-lband-B.ms had them).

Why: `rang-core split` derives WEIGHT and SIGMA from WEIGHT_SPECTRUM, which the archive
holds as 0 on the cross hands; with SIGMA 0 there, calibrate's time pre-averaging
(`average_time: true`) flags the cross hands of every averaged cell after a pre-apply,
and the gain solve's minblperant counts no cell with a flagged correlation, so G0 wrote
no solutions (see README.md). WEIGHT_SPECTRUM is left as split wrote it (unused with
data.weights: uniform)."""

import sys

import numpy as np
from casacore import tables as ct

t = ct.table(sys.argv[1], readonly=False, ack=False)
n = t.nrows()
for start in range(0, n, 200000):
    k = min(200000, n - start)
    ones = np.ones((k, 4), np.float32)
    t.putcol("WEIGHT", ones, start, k)
    t.putcol("SIGMA", ones, start, k)
t.close()
print("set", n, "rows")
