# SPDX-License-Identifier: MIT
"""Tiled column puts and the selfcal apply, one extension per process (#637).

    python research/results/writer-637/bench.py <extension file> <scratch directory>

Prints one JSON line per case: seconds of each repeat and the SHA-256 over the
table's data files (`table.f*`), which must not depend on the extension. Needs
about 3 GB of memory and of disk; set RAYON_NUM_THREADS."""

import hashlib
import importlib.machinery
import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path
from time import perf_counter, process_time

import numpy as np
import snel

ROOT = Path(__file__).resolve().parents[3]
REPEATS = 3
NROW, NCHAN, NCORR = 20160, 1024, 4
CASES = [  # column, tile (casacore order, rows last)
    ("DATA", (4, 1024, 32)),
    ("DATA", (4, 64, 512)),
    ("DATA", (4, 1024, 1)),
    ("FLAG", (4, 1024, 256)),
    ("FLAG", (4, 64, 4096)),
]


def load_extension(path):
    loader = importlib.machinery.ExtensionFileLoader("snel._core", str(path))
    spec = importlib.util.spec_from_file_location("snel._core", path, loader=loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules["snel._core"] = snel._core = module
    loader.exec_module(module)


def digest(table):
    h = hashlib.sha256()
    for path in sorted(table.glob("table.f*")):
        h.update(path.name.encode())
        with path.open("rb") as f:
            h.update(hashlib.file_digest(f, "sha256").digest())
    return h.hexdigest()


def timed(call):
    wall, cpu = perf_counter(), process_time()
    call()
    return round(perf_counter() - wall, 3), round(process_time() - cpu, 3)


def report(case, times, table):
    wall, cpu = zip(*times)
    row = {"case": case, "wall": wall, "cpu": cpu, "sha256": digest(table)[:16]}
    print(json.dumps(row), flush=True)


def main(extension, scratch):
    load_extension(extension)
    sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "examples")]
    import test_put_tiles_637 as tiles
    import w1_writeback
    from snel import cal_selfcal, core_ms_write, core_writeback

    print(json.dumps({"threads": os.environ.get("RAYON_NUM_THREADS")}))
    tiles.NCHAN = NCHAN
    shape = (NROW, NCHAN, NCORR)
    table = scratch / "bench-637.tab"
    for name, tile in CASES:
        shutil.rmtree(table, ignore_errors=True)
        tiles.make(table, [name], tile, NROW)
        value = tiles.values(name, shape, 637)

        def put(name=name, value=value):
            t.putcol(name, value)
            t.flush()

        with core_ms_write.open_table(table, readonly=False) as t:
            times = [timed(put) for _ in range(REPEATS)]
        report([name, tile], times, table)
    shutil.rmtree(table)

    # The apply as `stage_selfcal` runs it: a new output column, then again.
    ms = w1_writeback.make_ms(
        scratch / "bench-637.ms", NROW, NCHAN, flag="tiled", nant=64
    )
    rng = np.random.default_rng(637)
    sol = cal_selfcal.identity(np.arange(NROW), 0, 64, np.arange(NCHAN) + 1e9)
    sol.gains = np.exp(1j * rng.normal(0, 0.3, sol.gains.shape))
    times = []
    for _ in range(REPEATS):
        with core_writeback.WriteBack(ms, stage="bench") as w:
            times.append(
                timed(
                    lambda w=w: cal_selfcal.apply(
                        w, sol, input_column="DATA", output_column="CORRECTED_DATA"
                    )
                )
            )
    report("selfcal apply", times, ms)
    shutil.rmtree(ms)
    shutil.rmtree(f"{ms}.flagversions")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
