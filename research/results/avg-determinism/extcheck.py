# SPDX-License-Identifier: MIT
"""Which accumulation an installed build has (issue #468): the core's
`cal_chunks.accumulate` on 9 targets x 40 rows, one block against blocks of
1, 2, 3 and 7 rows. Prints the extension's path and `block-independent:
True` (the fix) or `False` (main's pairwise per block)."""

import numpy as np
from rang import cal_chunks
from rang import core as _core

ext = _core.extension()
print("extension", ext.__file__)
assert hasattr(ext, "cal_average_accumulate")
rng = np.random.default_rng(468)
nt, nchan, nrow = 9, 4, 360
shape = (nrow, nchan, 4)
data = (rng.normal(size=shape) + 1j * rng.normal(size=shape)).astype(np.complex64)
model = (rng.normal(size=shape) + 1j * rng.normal(size=shape)).astype(np.complex64)
weights = rng.uniform(0.1, 3, shape).astype(np.float32)
flag = rng.random(shape) < 0.1
skip = np.zeros(nrow, bool)
here = (np.arange(nrow) % nt).astype(np.int64)


def sums(step):
    sw = np.zeros((nt, nchan, 4))
    swd = np.zeros((nt, nchan, 4), np.complex128)
    swm = np.zeros((nt, nchan, 4), np.complex128)
    for r in range(0, nrow, step):
        s = slice(r, r + step)
        cal_chunks.accumulate(
            sw, swd, swm, data[s], model[s], weights[s], flag[s], skip[s], here[s]
        )
    return sw.tobytes() + swd.tobytes() + swm.tobytes()


whole = sums(nrow)
print("block-independent:", all(sums(k) == whole for k in (1, 2, 3, 7)))
