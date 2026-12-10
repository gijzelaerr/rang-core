"""Where _field_angles time goes, and whether a subset of times gives the
same angle bits as the whole field (issue #450 step 2)."""

import sys
import time
from pathlib import Path

import numpy as np
from rang import cal_pol, core_ms

ms = Path(sys.argv[1])
t0 = time.perf_counter()
with core_ms.open_table(ms) as t:
    fid, tm, a1, a2 = (
        t.getcol(k) for k in ("FIELD_ID", "TIME", "ANTENNA1", "ANTENNA2")
    )
t1 = time.perf_counter()
print(f"rows {len(fid)} metadata read {t1 - t0:.2f} s")
for f in np.unique(fid):
    sel = fid == f
    times = np.unique(tm[sel])
    used = np.union1d(a1[sel], a2[sel]).astype(np.int64)
    s = time.perf_counter()
    full = cal_pol.angle_table_at(ms, times, used, int(f), "casa")
    e = time.perf_counter()
    print(
        f"field {f}: {len(times)} times {len(used)} antennas angle_table_at {e - s:.2f} s"
    )
    for name, idx in (
        ("one", [len(times) // 2]),
        ("half", np.arange(len(times) // 2)),
        ("odd", np.arange(1, len(times), 3)),
    ):
        idx = np.asarray(idx)
        _, q = cal_pol.angle_table_at(ms, times[idx], used, int(f), "casa")
        same = q.tobytes() == full[1][idx].tobytes()
        print(
            f"   subset {name} ({len(idx)}): bitwise equal {same}, max diff {np.abs(q - full[1][idx]).max():.3e}"
        )
