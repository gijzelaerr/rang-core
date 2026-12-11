# SPDX-License-Identifier: MIT
"""FLAG read micro-benchmark for #490 (after reader-reuse-2/read_micro.py).

`python flag_micro.py <ms> <out.json> [repeats]` (nash): FLAG alone, in
8,000-row ranges (`flag_range`, apply's chunk reads) and by `read_rows` for
8 blocks of baselines (`flag_rows`, the flag stage's block reads), warm page
cache; per pattern the read calls' wall, user, sys, minor faults and the
SHA-256 of the bytes read. The first run of each pattern warms the cache.
"""

import hashlib
import json
import resource
import sys
import time

import numpy as np
from rang import _core

ms, out = sys.argv[1], sys.argv[2]
repeats = int(sys.argv[3]) if len(sys.argv) > 3 else 3
t = _core.MsTable(ms)
desc = json.loads(t.describe())
nrows = desc["nrows"]
a1 = np.frombuffer(t.read("ANTENNA1", 0, 0)[0], np.int32)
a2 = np.frombuffer(t.read("ANTENNA2", 0, 0)[0], np.int32)
nant = int(max(a1.max(), a2.max())) + 1
bl = a1.astype(np.int64) * nant + a2
blocks = np.array_split(np.unique(bl), 8)
block_rows = [np.flatnonzero(np.isin(bl, b)).astype(np.uint64) for b in blocks]
acc = [0.0, 0.0, 0.0, 0]


def usage():
    r = resource.getrusage(resource.RUSAGE_SELF)
    return time.perf_counter(), r.ru_utime, r.ru_stime, r.ru_minflt


def timed(fn, *args):
    a = usage()
    value = fn(*args)
    b = usage()
    for i in range(4):
        acc[i] += b[i] - a[i]
    return value


def flag_range(h):
    n = 0
    for s in range(0, nrows, 8000):
        b = timed(t.read, "FLAG", s, min(8000, nrows - s))[0]
        h.update(b)
        n += len(b)
    return n


def flag_rows(h):
    n = 0
    for rows in block_rows:
        b = timed(t.read_rows, "FLAG", rows)[0]
        h.update(b)
        n += len(b)
    return n


result = {"ms": ms, "nrows": nrows, "patterns": {}}
for name, fn in (("flag_range", flag_range), ("flag_rows", flag_rows)):
    runs = []
    for _ in range(repeats + 1):
        h = hashlib.sha256()
        acc[:] = [0.0, 0.0, 0.0, 0]
        n = fn(h)
        runs.append(
            {
                "wall": round(acc[0], 3),
                "user": round(acc[1], 3),
                "sys": round(acc[2], 3),
                "minflt": acc[3],
                "bytes": n,
                "sha256": h.hexdigest(),
            }
        )
    result["patterns"][name] = {"warm_runs": runs[1:], "cold": runs[0]}
    print(name, runs[1:], flush=True)
with open(out, "w", encoding="utf-8") as fh:
    json.dump(result, fh, indent=1)
