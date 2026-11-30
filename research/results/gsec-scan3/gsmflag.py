"""argv: MS c0 c1 [--long M]: add flags on field 2 channels c0..c1 (inclusive), optionally only baselines longer than M metres"""

import sys

import numpy as np
from rang import core_ms_write

ms, c0, c1 = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
t = core_ms_write.open_table(ms, readonly=False)
f = t.getcol("FIELD_ID")
uvw = t.getcol("UVW")
a1 = t.getcol("ANTENNA1")
a2 = t.getcol("ANTENNA2")
sel = f == 2
if "--long" in sys.argv:
    sel &= np.hypot(uvw[:, 0], uvw[:, 1]) > float(
        sys.argv[sys.argv.index("--long") + 1]
    )
fl = t.getcol("FLAG")
r = np.flatnonzero(sel & (a1 != a2))
# what's unflagged in the band before
band = fl[r][:, c0 : c1 + 1, 0]
blen = np.hypot(uvw[r, 0], uvw[r, 1])
print(
    f"unflagged in band before: {(~band).mean():.3f}; of the unflagged cells, on baselines > 700 m: {((~band) & (blen[:, None] > 700)).sum() / max((~band).sum(), 1):.3f}"
)
fl[r, c0 : c1 + 1, :] = True
t.putcol("FLAG", fl)
t.close()
