# SPDX-License-Identifier: MIT
"""Issue #467: time `flagversions.save` alone, many times, on one MS.

    python savebench.py <ms> <chunk_rows> <reps> <out.json> [label]

Before each save the MS's `<ms>.flagversions` is removed (the MS is a
symlink tree of a read-only fixture in the run root, so only that directory
is written). Each save records wall, process CPU (all threads), the main
thread's CPU, and the wall and calls of the parts below (summed over
threads; inclusive), plus /proc/meminfo Dirty and Writeback before the save.
"""

import json
import os
import shutil
import sys
import threading
import time
from collections import defaultdict
from pathlib import Path

from rang import core_ms, core_ms_write
from rang.formats import flagversions

PARTS = defaultdict(lambda: [0, 0.0])
LOCK = threading.Lock()


def wrap(owner, name, tag):
    f = getattr(owner, name)

    def g(*a, **k):
        t0 = time.perf_counter()
        try:
            return f(*a, **k)
        finally:
            dt = time.perf_counter() - t0
            with LOCK:
                PARTS[tag][0] += 1
                PARTS[tag][1] += dt

    setattr(owner, name, g)


for owner, name, tag in (
    (os, "fsync", "os.fsync"),
    (os, "replace", "os.replace"),
    (shutil, "rmtree", "rmtree"),
    (flagversions, "_fsync_dir", "fsync_dir"),
    (flagversions, "_fsync_tree", "fsync_tree"),
    (flagversions, "_list", "list"),
    (flagversions, "_create", "create"),
    (flagversions, "_differs", "differs"),
    (flagversions, "_digest", "digest"),
    (core_ms_write.Table, "putcol", "putcol"),
    (core_ms_write.Table, "flush", "flush"),
    (core_ms_write.Table, "close", "w.close"),
    (core_ms.Table, "getcol", "getcol"),
):
    if hasattr(owner, name):
        wrap(owner, name, tag)


def meminfo():
    out = {}
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            k, v = line.split(":", 1)
            if k in ("Dirty", "Writeback"):
                out[k] = int(v.split()[0])
    except OSError:
        pass
    return out


def main():
    ms, chunk_rows, reps, out = (
        sys.argv[1],
        int(sys.argv[2]),
        int(sys.argv[3]),
        sys.argv[4],
    )
    label = sys.argv[5] if len(sys.argv) > 5 else ""
    top = Path(ms + ".flagversions")
    runs = []
    for i in range(reps):
        if top.exists():
            shutil.rmtree(str(top))
        PARTS.clear()
        mem = meminfo()
        w0, c0, m0 = time.perf_counter(), time.process_time(), time.thread_time()
        flagversions.save(ms, f"bench_{i}", "savebench", chunk_rows=chunk_rows)
        rec = {
            "rep": i,
            "wall": time.perf_counter() - w0,
            "cpu": time.process_time() - c0,
            "main_cpu": time.thread_time() - m0,
            "mem_before_kB": mem,
            "load": Path("/proc/loadavg").read_text().split()[:3],
            "parts": {k: [v[0], round(v[1], 4)] for k, v in sorted(PARTS.items())},
        }
        runs.append(rec)
        print(label, i, round(rec["wall"], 3), round(rec["cpu"], 3), flush=True)
    if top.exists():
        shutil.rmtree(str(top))
    Path(out).write_text(
        json.dumps(
            {"label": label, "ms": ms, "chunk_rows": chunk_rows, "runs": runs}, indent=1
        )
    )


main()
