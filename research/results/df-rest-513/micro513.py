# SPDX-License-Identifier: MIT
"""Issue #513: `cal_gain.frequency_averaged` on one array, the whole array
at once (`_frequency_averaged`, main's function) against row blocks of
several sizes; best of 3, bytes compared. Usage: micro513.py [rows] [chan]."""

import sys
import time

import numpy as np
from rang import cal_gain

rows = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
chan = int(sys.argv[2]) if len(sys.argv) > 2 else 1024
rng = np.random.default_rng(513)
shape = (rows, chan, 4)
data = (rng.normal(size=shape) + 1j * rng.normal(size=shape)).astype(np.complex64)
model = (rng.normal(size=shape) + 1j * rng.normal(size=shape)).astype(np.complex64)
weights = rng.uniform(0.5, 2.0, shape).astype(np.float32)
flag = rng.random(shape) < 0.2


def best(fn):
    out, sec = None, []
    for _ in range(3):
        t0 = time.perf_counter()
        out = fn(data, model, weights, flag)
        sec.append(time.perf_counter() - t0)
    return out, min(sec)


want, sec = best(cal_gain._frequency_averaged)
print(f"shape {shape}: whole array {sec:.3f} s")
for log2 in (12, 14, 16, 17, 18, 20, 22):
    cal_gain.FREQUENCY_AVERAGE_CELLS = 1 << log2
    got, sec = best(cal_gain.frequency_averaged)
    same = all(g.tobytes() == w.tobytes() for g, w in zip(got, want, strict=True))
    print(f"  blocks of 2^{log2} cells: {sec:.3f} s, bytes equal {same}")
