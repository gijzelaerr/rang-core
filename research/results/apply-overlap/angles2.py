"""angle_table_at per field of a fixture: seconds and the SHA-256 of the table
(run under the old and the new cal_pol to compare bits; issue #450)."""

import hashlib
import importlib.util
import os
import sys
import time
from pathlib import Path

import numpy as np
import rang

if os.environ.get("OLD_CAL_POL"):
    sp = importlib.util.spec_from_file_location(
        "rang.cal_pol", os.environ["OLD_CAL_POL"]
    )
    m = importlib.util.module_from_spec(sp)
    sys.modules["rang.cal_pol"] = m
    sp.loader.exec_module(m)
    rang.cal_pol = m
from rang import cal_pol, core_ms

print("cal_pol", cal_pol.__file__)
ms = Path(sys.argv[1])
with core_ms.open_table(ms) as t:
    fid, tm, a1, a2 = (
        t.getcol(k) for k in ("FIELD_ID", "TIME", "ANTENNA1", "ANTENNA2")
    )
cal_pol.angle_table_at(
    ms, np.unique(tm)[:1], np.array([0]), 0, "casa"
)  # warm imports and IERS
tot = 0.0
for f in np.unique(fid):
    sel = fid == f
    times = np.unique(tm[sel])
    used = np.union1d(a1[sel], a2[sel]).astype(np.int64)
    s = time.perf_counter()
    tt, q = cal_pol.angle_table_at(ms, times, used, int(f), "casa")
    e = time.perf_counter()
    tot += e - s
    print(
        f"field {f}: {len(times)} times {e - s:.3f} s sha {hashlib.sha256(tt.tobytes() + q.tobytes()).hexdigest()[:16]}"
    )
print(f"total {tot:.3f} s")
