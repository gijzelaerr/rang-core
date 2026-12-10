# SPDX-License-Identifier: MIT
"""The time average's f64 sums (`rang.cal_chunks.accumulate_numpy`, the
reference of `core/src/cal/average.rs`) over one block of source rows and
over blocks of `step` rows: 30 baselines x 64 integrations x 64 channels,
one averaged row per baseline. Run from the repository root:
python research/results/df-determinism/numpy_blocks.py

Measured 2026-12-10 (glacier, NumPy 2.5.4): cells differing from one block,
of 7,680: step 30: 6,388; 60: 6,379; 300: 6,220; 900: 5,949; 901: 5,947."""

import sys

import numpy as np

sys.path.insert(0, "python")
from rang import cal_chunks

rng = np.random.default_rng(1)
nint, nbl, nch = 64, 30, 64
nrow = nint * nbl
here = np.tile(np.arange(nbl), nint)
shape = (nrow, nch, 4)
data = (rng.standard_normal(shape) + 1j * rng.standard_normal(shape)).astype(
    np.complex64
)
model = data.copy()
w = rng.random(shape).astype(np.float32)
flag = np.zeros(shape, bool)
skip = np.zeros(nrow, bool)


def run(step):
    sw = np.zeros((nbl, nch, 4))
    swd = np.zeros_like(sw, complex)
    swm = np.zeros_like(swd)
    for b in range(0, nrow, step):
        s = slice(b, b + step)
        cal_chunks.accumulate_numpy(
            sw, swd, swm, data[s], model[s], w[s], flag[s], skip[s], here[s]
        )
    return swd / sw


ref = run(nrow)
for step in (30, 60, 300, 900, 901):
    print(f"step {step}: {int((run(step) != ref).sum())} of {ref.size} cells differ")
