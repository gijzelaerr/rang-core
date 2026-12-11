# SPDX-License-Identifier: MIT
"""Issue #484: time the KCROSS and Xf kernels (rang._core.cal_kcross_solve,
cal_xf_solve) alone on synthetic arrays shaped like dev-cal's field 1
(1,024 channels), with wall and process CPU time, so the CPU utilisation
of a solve of a fraction of a second is measured directly.

    RAYON_NUM_THREADS=N python probe.py NROW NTIME [REPEATS]

Prints one JSON line per kernel and repeat, plus the SHA-256 of the outputs
(equal across thread counts for a thread-invariant kernel). Seed 484.
"""

import hashlib
import json
import os
import sys
import time

import numpy as np
from rang import core

_core = core.extension()

nrow, ntime = int(sys.argv[1]), int(sys.argv[2])
reps = int(sys.argv[3]) if len(sys.argv) > 3 else 3
nchan = 1024
rng = np.random.default_rng(484)
n = nrow * nchan
data = rng.standard_normal(8 * n, dtype=np.float32)
model = rng.standard_normal(8 * n, dtype=np.float32)
weight = rng.uniform(0.5, 2.0, 4 * n).astype(np.float32)
flag = (rng.random(4 * n) < 0.1).astype(np.uint8)
flag_row = np.zeros(nrow, np.uint8)
nant = 63
pairs = [(p, q) for p in range(nant) for q in range(p, nant)]
a1 = np.array([pairs[r % len(pairs)][0] for r in range(nrow)], np.uint32)
a2 = np.array([pairs[r % len(pairs)][1] for r in range(nrow)], np.uint32)
tb = (np.arange(nrow) * ntime // nrow).astype(np.uint32)
freq = 544e6 + 1088e6 * (np.arange(nchan) + 0.5) / nchan
args = (nrow, nchan, ntime, data, model, weight, flag, flag_row, a1, a2, tb, freq)
threads = os.environ.get("RAYON_NUM_THREADS", "default")


def run(name, call, outs):
    for i in range(reps):
        t0, c0 = time.perf_counter(), time.process_time()
        call(*args, *outs)
        wall, cpu = time.perf_counter() - t0, time.process_time() - c0
        h = hashlib.sha256(b"".join(o.tobytes() for o in outs)).hexdigest()[:16]
        print(json.dumps({
            "kernel": name, "rep": i, "threads": threads, "nrow": nrow,
            "nchan": nchan, "ntime": ntime, "cells": n, "wall_s": round(wall, 4),
            "cpu_s": round(cpu, 4), "cores": round(cpu / wall, 2),
            "ns_per_cell": round(1e9 * wall / n, 2), "sha256_16": h,
        }), flush=True)


run("kcross", _core.cal_kcross_solve,
    (np.zeros(ntime), np.zeros(ntime, np.uint8), np.zeros(ntime),
     np.zeros(2 * ntime * nchan)))
run("xf", _core.cal_xf_solve,
    (np.zeros(2 * ntime * nchan), np.zeros(ntime * nchan, np.uint8),
     np.zeros(ntime * nchan)))
