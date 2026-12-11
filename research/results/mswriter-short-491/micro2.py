"""#491 micro-benchmark: many short MsWriter reads and flushed puts on a
fresh copy of an MS. Usage: micro2.py <src-ms> <work-dir> <label> [N] [seed]
Phases (each N calls, rows sorted, 3-row runs):
  read_clean   getcol FLAG, nothing written since the last flush
  cycle        getcol FLAG, OR a pattern in, putcol, flush (the #466 shape)
  cycle_nosync the same with set_sync(False)
  put_flush    putcol FLAG_ROW 3 rows + flush
Prints JSON: ms per call, sha256 of the MS files (table.lock apart), of
table.lock, and of every value read."""

import hashlib
import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np
from rang import core_ms_write

src, work, label = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
N = int(sys.argv[4]) if len(sys.argv) > 4 else 300
seed = int(sys.argv[5]) if len(sys.argv) > 5 else 491
ms = work / f"{label}.ms"
if ms.exists():  # a copy left by a failed run
    for f in [ms, *ms.rglob("*")]:
        f.chmod(f.stat().st_mode | 0o700 if f.is_dir() else f.stat().st_mode | 0o200)
    shutil.rmtree(ms)
shutil.copytree(src, ms)
for f in [ms, *ms.rglob("*")]:  # the fixtures are read only
    f.chmod(f.stat().st_mode | 0o200)
reads = hashlib.sha256()
res = {"label": label, "N": N, "src": str(src)}
with core_ms_write.open_table(ms, readonly=False) as t:
    nrow = t.nrows()
    rng = np.random.default_rng(seed)
    starts = [int(s) for s in np.sort(rng.choice(nrow - 3, 4 * N, replace=False))]
    t.getcol("FLAG", 0, 1)  # first open outside the timings

    def phase(name, rows, body):
        t0 = time.perf_counter()
        for s in rows:
            body(s)
        res[name] = round((time.perf_counter() - t0) / len(rows) * 1e3, 4)

    phase(
        "read_clean",
        starts[0::4],
        lambda s: reads.update(t.getcol("FLAG", s, 3).tobytes()),
    )

    def cycle(s):
        f = t.getcol("FLAG", s, 3)
        reads.update(f.tobytes())
        f[:, ::5, 0] = True
        t.putcol("FLAG", f, s)
        t.flush()

    phase("cycle", starts[1::4], cycle)
    t._writer.set_sync(False)
    phase("cycle_nosync", starts[2::4], cycle)
    t._writer.set_sync(True)

    def put_flush(s):
        t.putcol("FLAG_ROW", np.ones(3, bool), s)
        t.flush()

    phase("put_flush", starts[3::4], put_flush)
    reads.update(t.getcol("FLAG", 0, 0).tobytes())
h = hashlib.sha256()
for p in sorted(ms.rglob("*")):
    if p.is_file() and p.name != "table.lock":
        h.update(p.relative_to(ms).as_posix().encode())
        h.update(p.read_bytes())
res["ms_sha256"] = h.hexdigest()
res["lock_sha256"] = hashlib.sha256((ms / "table.lock").read_bytes()).hexdigest()
res["reads_sha256"] = reads.hexdigest()
print(json.dumps(res), flush=True)
shutil.rmtree(ms)
