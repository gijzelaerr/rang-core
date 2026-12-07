#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""k-parallel (research/k-parallel.md): the added arm for the plain K
(`kind="delay"`, `core/src/cal/delay.rs`), which the calibrate stage never
runs. `rang.cal_delay.gaincal(kind="delay")` on one field of an MS opened
read only (dev-cal's frozen MS), every sample (no time averaging), so each
solution interval holds a scan's cells. Times every `cal_delay_solve` kernel
call (the extension's function wrapped, nothing else changed) and writes OUT
(JSON): the kernel and whole-call seconds and the SHA-256 of every array of
the solution and of the table's columns. Run once per arm (venv) with the
same arguments; the hashes must be equal.

Usage: kdelay_arm.py MS OUT [--field 0] [--solint inf] [--refant 0]
"""

import argparse
import hashlib
import json
import os
import time

import numpy as np
from rang import cal_delay, core


def sha(a):
    a = np.ascontiguousarray(a)
    return hashlib.sha256(a.tobytes() + str((a.dtype, a.shape)).encode()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ms")
    ap.add_argument("out")
    ap.add_argument("--field", type=int, default=0)
    ap.add_argument("--solint", default="inf")
    ap.add_argument("--refant", type=int, default=0)
    a = ap.parse_args()
    ext = core.extension()
    orig, calls = ext.cal_delay_solve, []

    def timed(*args):
        t = time.perf_counter()
        r = orig(*args)
        calls.append(round(time.perf_counter() - t, 3))
        return r

    ext.cal_delay_solve = timed
    t0 = time.perf_counter()
    table, sol, _info = cal_delay.gaincal(
        a.ms, field_id=a.field, solint=a.solint, refant=a.refant, kind="delay"
    )
    whole = time.perf_counter() - t0
    hashes = {
        k: sha(v)
        for k, v in vars(sol).items()
        if isinstance(v, np.ndarray) and v is not None
    }
    hashes["iterations"] = sol.iterations
    hashes["converged_fraction"] = float(sol.converged_fraction).hex()
    cols = {}
    for name in dir(table):
        v = getattr(table, name, None)
        if isinstance(v, np.ndarray):
            cols[name] = sha(v)
    report = {
        "ms": a.ms,
        "field": a.field,
        "solint": a.solint,
        "refant": a.refant,
        "rayon_threads": os.environ.get("RAYON_NUM_THREADS"),
        "extension": ext.__file__,
        "kernel_seconds": calls,
        "gaincal_seconds": round(whole, 1),
        "shape": list(sol.delays.shape),
        "solution_sha256": hashes,
        "table_sha256": cols,
    }
    with open(a.out, "w") as f:
        json.dump(report, f, indent=1)
    print(json.dumps({k: report[k] for k in ("kernel_seconds", "gaincal_seconds")}))


if __name__ == "__main__":
    main()
