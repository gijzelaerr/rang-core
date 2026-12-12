import sys
import time

import numpy as np

sys.path.insert(0, sys.argv[1])
from rang import cal_pol

xyz = np.loadtxt(sys.argv[2], usecols=(0, 1, 2))
print("numpy", np.__version__)
for T in [100, 450, 2000, 7200]:
    times = 5058126000.0 + np.arange(T) * 8.0
    cal_pol._casa_sky(times, 0.0873, -1.0)
    ts, to, tn = [], [], []
    for rep in range(7):
        t0 = time.perf_counter()
        sky = cal_pol._casa_sky(times, 0.0873, -1.0)
        t1 = time.perf_counter()
        for a in range(64):
            cal_pol._casa_at(sky, xyz[a])
        t2 = time.perf_counter()
        cal_pol._casa_many(sky, xyz)
        t3 = time.perf_counter()
        ts.append(t1 - t0)
        to.append(t2 - t1)
        tn.append(t3 - t2)
    m = np.median
    print(
        f"T={T:5d} sky {m(ts) * 1e3:8.1f} ms | loop {m(to) * 1e3:7.1f} ms -> broadcast {m(tn) * 1e3:7.1f} ms | table {(m(ts) + m(to)) * 1e3:8.1f} -> {(m(ts) + m(tn)) * 1e3:8.1f} ms"
    )
