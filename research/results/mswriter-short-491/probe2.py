# ruff: noqa: SIM115, UP031  (run as recorded, #491)
import shutil
import sys
import time
from pathlib import Path

import numpy as np
from rang import core_ms_write

src = Path(sys.argv[1])
ms = Path(sys.argv[2])
N = 100
if ms.exists():
    shutil.rmtree(ms)
shutil.copytree(src, ms)
for sync in (True, False):
    with core_ms_write.open_table(ms, readonly=False) as t:
        t._writer.set_sync(sync)
        kept = open(ms / "table.f1_TSM0", "rb")
        a1 = a2 = a3 = 0.0
        for i in range(N):
            t.putcol("FLAG", np.ones((2, 64, 4), bool), 100 * i)
            t.flush()
            a = time.perf_counter()
            kept.seek(4096 * i)
            kept.read(4096)
            b = time.perf_counter()
            open(ms / "table.f1_TSM0", "rb").read(4096)
            c = time.perf_counter()
            open(ms / "table.f1", "rb").read()
            d = time.perf_counter()
            a1 += b - a
            a2 += c - b
            a3 += d - c
        kept.close()
        print(
            "sync",
            sync,
            "kept-handle %.3f  fresh-open tile %.3f  fresh-open header %.3f ms"
            % (a1 / N * 1e3, a2 / N * 1e3, a3 / N * 1e3),
        )
