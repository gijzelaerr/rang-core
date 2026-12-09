# SPDX-License-Identifier: MIT
# Own copy of p3.ms (gate3c-averaging) with the cross hands weighted and
# flagged apart from the parallel hands, so that each output channel has two
# beams (as E2-B's joined-IQUV runs do). Seeded.
import numpy as np
from rang import core_ms_write as w

ms = "D:/rang/tmp/20261207-iquv-memory/cut.ms"
rng = np.random.default_rng(20261204)
with w.open_table(ms, readonly=False) as t:
    n = t.nrows() if callable(t.nrows) else t.nrows
    step = 50000
    for r0 in range(0, n, step):
        k = min(step, n - r0)
        ws = t.getcol("WEIGHT_SPECTRUM", r0, k)
        fl = t.getcol("FLAG", r0, k)
        fac = rng.uniform(0.5, 1.5, size=(k, 1)).astype(np.float32)
        ws[..., 1] *= fac
        ws[..., 2] *= fac
        cross = rng.random((k, ws.shape[1])) < 0.05
        par = rng.random((k, ws.shape[1])) < 0.03
        fl[..., 1] |= cross
        fl[..., 2] |= cross
        fl[..., 0] |= par
        fl[..., 3] |= par
        t.putcol("WEIGHT_SPECTRUM", ws, r0, k)
        t.putcol("FLAG", fl, r0, k)
print("done", n)
