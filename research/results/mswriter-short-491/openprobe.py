# ruff: noqa: UP031  (run as recorded, #491)
import time

from rang import core_ms

ms = "/home/gijs/rang-data/dev-fixtures/dev-smoke/dev-smoke.ms"
N = 200
t0 = time.perf_counter()
for i in range(N):
    with core_ms.open_table(ms) as t:
        pass
a = (time.perf_counter() - t0) / N * 1e3
with core_ms.open_table(ms) as t:
    print("columns", len(t.colnames()))
    t0 = time.perf_counter()
    for i in range(N):
        t.getcol("FLAG", 1000 * i, 3)
    b = (time.perf_counter() - t0) / N * 1e3
print("open %.3f ms, getcol 3 rows on an open table %.3f ms" % (a, b))
