# ruff: noqa: SIM115  (run as recorded, #491)
import sys
import time
from pathlib import Path

import numpy as np
from rang import core_ms_write

ms = Path(sys.argv[1])
N = 100
files = sorted(p.name for p in ms.iterdir() if p.is_file())
print(files)
with core_ms_write.open_table(ms, readonly=False) as t:
    t._writer.set_sync(False)
    tot = {}
    for i in range(N):
        t.putcol("FLAG", np.ones((2, 64, 4), bool), 100 * i)
        t.flush()
        for f in files:
            a = time.perf_counter()
            try:
                open(ms / f, "rb").read(4096)
            except OSError:
                pass
            tot[f] = tot.get(f, 0) + time.perf_counter() - a
    for f, v in tot.items():
        print(f, "%.3f ms" % (v / N * 1e3))
