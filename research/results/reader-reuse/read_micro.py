# SPDX-License-Identifier: MIT
"""Micro-benchmark of the MS reader's tiled path (issue #439, reader-reuse).

`python read_micro.py <ms> <out.json> [repeats]` (nash): reads columns of a
Measurement Set through `rang._core.MsTable` in the patterns the stages use,
on a warm page cache, and records per pattern the read calls' wall, user and system
seconds, minor page faults and the SHA-256 of the bytes read (main and the
branch must give the same hashes). Patterns:

- `range`: DATA, FLAG and WEIGHT_SPECTRUM in 8,000-row ranges, whole cells
  (GeMClean's and apply's chunk reads);
- `rows`: DATA and FLAG by `read_rows` for blocks of baselines, rows
  ascending (the flag stage's block reads);
- `rows_slice`: DATA by `read_rows` for the same blocks, a quarter of the
  channels (a sliced read, as calibrate's band cuts).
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
names = {c["name"] for c in desc["columns"]}
a1 = np.frombuffer(t.read("ANTENNA1", 0, 0)[0], np.int32)
a2 = np.frombuffer(t.read("ANTENNA2", 0, 0)[0], np.int32)
nant = int(max(a1.max(), a2.max())) + 1
bl = a1.astype(np.int64) * nant + a2
order = np.unique(bl)
blocks = np.array_split(order, 8)
block_rows = [np.flatnonzero(np.isin(bl, b)).astype(np.uint64) for b in blocks]
nchan = t.read("DATA", 0, 1)[2][-1]
acc = [0.0, 0.0, 0.0, 0]


def usage():
    r = resource.getrusage(resource.RUSAGE_SELF)
    return time.perf_counter(), r.ru_utime, r.ru_stime, r.ru_minflt


def timed(fn, *args):
    """`fn(*args)`, its wall, user, sys and minor faults added to `acc`;
    the hashing outside is not counted."""
    a = usage()
    value = fn(*args)
    b = usage()
    for i in range(4):
        acc[i] += b[i] - a[i]
    return value


def pattern_range(h):
    nbytes = 0
    for col in ("DATA", "FLAG", "WEIGHT_SPECTRUM"):
        if col not in names:
            continue
        for s in range(0, nrows, 8000):
            b = timed(t.read, col, s, min(8000, nrows - s))[0]
            h.update(b)
            nbytes += len(b)
    return nbytes


def pattern_rows(h):
    nbytes = 0
    for rows in block_rows:
        for col in ("DATA", "FLAG"):
            b = timed(t.read_rows, col, rows)[0]
            h.update(b)
            nbytes += len(b)
    return nbytes


def pattern_rows_slice(h):
    nbytes = 0
    q = nchan // 4
    for rows in block_rows:
        b = timed(t.read_rows, "DATA", rows, [(q, q)])[0]
        h.update(b)
        nbytes += len(b)
    return nbytes


result = {"ms": ms, "nrows": nrows, "nchan": int(nchan), "patterns": {}}
for name, fn in (
    ("range", pattern_range),
    ("rows", pattern_rows),
    ("rows_slice", pattern_rows_slice),
):
    runs = []
    for _ in range(repeats + 1):  # the first run warms the page cache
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
