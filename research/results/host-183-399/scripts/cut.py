"""Host #183 cut: a read-only source MS -> a new MS with whole scan GSCAN and the first NDUMP dumps of scan TSCAN, all channels."""

import sys
import time

import numpy as np
from casacore import tables as ct

src_path, out, gscan, tscan, ndump = (
    sys.argv[1],
    sys.argv[2],
    int(sys.argv[3]),
    int(sys.argv[4]),
    int(sys.argv[5]),
)
t0 = time.time()
src = ct.table(src_path, readonly=True, ack=False, lockoptions="autonoread")
sc = src.getcol("SCAN_NUMBER")
tm = src.getcol("TIME")
mt = sc == tscan
ut = np.unique(tm[mt])[:ndump]
m = (sc == gscan) | (mt & (tm <= ut[-1]))
rows = np.flatnonzero(m)
print("rows", rows.size, "target dumps", ut.size, flush=True)
sel = src.selectrows(rows)
sel.copy(out, deep=True, valuecopy=True)
sel.close()
src.close()
d = ct.table(out, ack=False)
print(
    "out rows",
    d.nrows(),
    "dd rows",
    ct.table(out + "/DATA_DESCRIPTION", ack=False).nrows(),
    "s",
    round(time.time() - t0, 1),
)
