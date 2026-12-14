# SPDX-License-Identifier: MIT
"""parang-483: `rang._core.cal_parang_rotate` alone at dev-cal's shape (one
field chunk: 63 antennas, 1,953 baselines x 10 dumps x 1,024 channels), 15
calls; prints the median and minimum seconds and a hash of the output."""

import hashlib
import statistics
import time

import numpy as np
from rang import cal_pol

rng = np.random.default_rng(483)
nrow, nchan = 19_530, 1024
data = (
    rng.standard_normal((nrow, nchan, 4), np.float32)
    + 1j * rng.standard_normal((nrow, nchan, 4), np.float32)
).astype(np.complex64)
ap = rng.uniform(-3.0, 3.0, nrow)
aq = rng.uniform(-3.0, 3.0, nrow)
t = []
for _ in range(15):
    s = time.perf_counter()
    out = cal_pol.rotate(data, ap, aq)
    t.append(time.perf_counter() - s)
back = cal_pol.rotate(out, ap, aq, inverse=True)
h = hashlib.sha256(out.tobytes() + back.tobytes()).hexdigest()[:16]
print(
    f"rotate {nrow}x{nchan}: median {statistics.median(t):.4f} s min {min(t):.4f} s hash {h}"
)
