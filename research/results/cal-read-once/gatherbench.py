# SPDX-License-Identifier: MIT
"""Issue #78: a field cache read (gather) from a page-cached scratch file,
by a fresh memory map per read (main's `_gather`) and by `readinto` (the
branch). gatherbench.py DIR GB: a GB-sized file of 32 KiB rows (dev-cal's
DATA cell), read whole in 60 chunks of consecutive rows, three times each."""

import os
import sys
import time

import numpy as np

d, gb = sys.argv[1], float(sys.argv[2])
row = 1024 * 4 * 8
nrows = int(gb * 1e9) // row
path = os.path.join(d, "bench.bin")
with open(path, "wb") as f:
    block = np.random.default_rng(1).integers(0, 255, 64 * row, np.uint8).tobytes()
    for _ in range(nrows // 64):
        f.write(block)
nrows = (nrows // 64) * 64
chunks = np.array_split(np.arange(nrows), 60)
with open(path, "rb") as f:  # warm the page cache
    while f.read(1 << 26):
        pass


def by_mmap():
    for c in chunks:
        mm = np.memmap(path, np.complex64, "r", shape=(nrows, 1024, 4))
        out = np.empty((len(c), 1024, 4), np.complex64)
        out[:] = mm[c[0] : c[-1] + 1]
        del mm


def by_readinto():
    with open(path, "rb", buffering=0) as h:
        for c in chunks:
            out = np.empty((len(c), 1024, 4), np.complex64)
            view = memoryview(out).cast("B")
            h.seek(int(c[0]) * row)
            while len(view):
                view = view[h.readinto(view) :]


for name, fn in (("mmap", by_mmap), ("readinto", by_readinto)) * 3:
    t = time.perf_counter()
    fn()
    s = time.perf_counter() - t
    size = nrows * row / 1e9
    print(f"{name:9s} {size:.2f} GB {s:.2f} s {size / s:.2f} GB/s", flush=True)
os.remove(path)
