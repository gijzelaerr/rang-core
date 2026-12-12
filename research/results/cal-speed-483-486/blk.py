import sys
import time

import numpy as np

sys.path.insert(0, sys.argv[1])
from rang import cal_pol

xyz = np.loadtxt(sys.argv[2], usecols=(0, 1, 2))
times = 5058126000.0 + np.arange(2000) * 8.0
sky = cal_pol._casa_sky(times, 0.0873, -1.0)
ref = np.stack([cal_pol._casa_at(sky, xyz[a]) for a in range(64)], 1)
for b in [512, 2048, 4096, 8192, 32768]:
    cal_pol._CASA_BLOCK = b
    tt = []
    for rep in range(7):
        t0 = time.perf_counter()
        r = cal_pol._casa_many(sky, xyz)
        tt.append(time.perf_counter() - t0)
    assert r.tobytes() == ref.tobytes()
    print(b, f"{np.median(tt) * 1e3:.1f} ms")
