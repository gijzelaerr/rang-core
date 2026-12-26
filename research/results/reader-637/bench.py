# SPDX-License-Identifier: MIT
"""Reads of tiled columns, one extension per process (#637).

    python research/results/reader-637/bench.py <extension file> <scratch directory>

Prints one JSON line per case: seconds of each repeat, the SHA-256 of the
array, its size and by how much the process's peak memory rose (Linux). The
file is in the page cache. Needs about 3 GB of memory and 1 GB of disk; set
RAYON_NUM_THREADS."""

import hashlib
import json
import os
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "writer-637"), str(HERE.parents[2] / "tests")]
from bench import NCHAN, NCORR, NROW, load_extension, timed

REPEATS = 5
CASES = [  # column, tile (casacore order, rows last), channels
    ("DATA", (4, 1024, 32), None),
    ("DATA", (4, 64, 512), None),
    ("DATA", (4, 1024, 32), slice(100, 612)),
    ("FLAG", (4, 1024, 256), None),
    ("FLAG", (4, 64, 4096), None),
]


def memory(field):
    text = Path("/proc/self/status").read_text()
    return int(re.search(rf"{field}:\s+(\d+)", text)[1]) / 1024


def main(extension, scratch):
    load_extension(extension)
    import test_put_tiles_637 as tiles
    from snel import core_ms, core_ms_write

    print(json.dumps({"threads": os.environ.get("RAYON_NUM_THREADS")}))
    tiles.NCHAN = NCHAN
    table = scratch / "bench-637.tab"
    for name, tile, chans in CASES:
        shutil.rmtree(table, ignore_errors=True)
        tiles.make(table, [name], tile, NROW)
        with core_ms_write.open_table(table, readonly=False) as t:
            t.putcol(name, tiles.values(name, (NROW, NCHAN, NCORR), 637))
        got = []

        def read(name=name, chans=chans, got=got):
            got.append(t.getcol(name, chans=chans))

        times = []
        with core_ms.open_table(table) as t:
            for _ in range(REPEATS):
                got.clear()
                Path("/proc/self/clear_refs").write_text("5")
                before = memory("VmRSS")
                times.append(timed(read))
                peak = memory("VmHWM") - before
        wall, cpu = zip(*times)
        row = {
            "case": [name, tile, chans and [chans.start, chans.stop]],
            "wall": wall,
            "cpu": cpu,
            "sha256": hashlib.sha256(got[0].data).hexdigest()[:16],
            "MiB": round(got[0].nbytes / 2**20),
            "peak MiB": round(peak),
        }
        print(json.dumps(row), flush=True)
    shutil.rmtree(table)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
