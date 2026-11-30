"""argv: MS NPZ KEY  (KEY pre_any|pre_all|post_any|post_all|devsmoke) -> FLAG of field 2 scans 3,5 rows set; prints comparison"""

import sys

import numpy as np
from rang import core_ms_write

ms, npz, key = sys.argv[1:4]
z = np.load(npz)
shape = tuple(z["shape"])
t = core_ms_write.open_table(ms, readonly=False)
f = t.getcol("FIELD_ID")
sc = t.getcol("SCAN_NUMBER")
rows = np.flatnonzero((f == 2) & np.isin(sc, [3, 5]))
assert len(rows) == shape[0]
tm = t.getcol("TIME")[rows]
a1 = t.getcol("ANTENNA1")[rows]
a2 = t.getcol("ANTENNA2")[rows]
assert np.allclose(tm, z["time"]) and np.all(a1 == z["a1"]) and np.all(a2 == z["a2"])
full = t.getcol("FLAG")
cur = full[rows]
new = np.unpackbits(z[key])[: np.prod(shape)].reshape(shape).astype(bool)
s3 = sc[rows] == 3
for name, x in (("current", cur), (key, new)):
    print(f"{name}: scan3 {x[s3].mean():.3f} scan5 {x[~s3].mean():.3f}")
print(
    "cur-flagged & not new:",
    (cur & ~new)[s3].mean(),
    " new & not cur:",
    (new & ~cur)[s3].mean(),
)
if "--write" in sys.argv:
    full[rows] = new
    t.putcol("FLAG", full)
    t.flush() if hasattr(t, "flush") else None
    print("written")
t.close()
