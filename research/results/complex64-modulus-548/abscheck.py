# SPDX-License-Identifier: MIT
"""#548: NumPy complex64 abs against the FMA and plain kernels and hypotf."""

import numpy as np

rng = np.random.default_rng(1)
n = 1_000_003
re = (rng.standard_normal(n) * np.exp(rng.uniform(-8, 8, n))).astype(np.float32)
im = (rng.standard_normal(n) * np.exp(rng.uniform(-8, 8, n))).astype(np.float32)
z = (re + 1j * im).astype(np.complex64)
a = np.abs(z)
L = np.maximum(np.abs(re), np.abs(im))
S = np.minimum(np.abs(re), np.abs(im))
r = (S / L).astype(np.float32)
# fma(r,r,1) in f32: exact r*r in f64 then +1 exactly needs care; use float128 if available
rr = r.astype(np.longdouble)
f = (rr * rr + 1).astype(
    np.float32
)  # longdouble 64-bit mantissa: r*r exact (48 bits)+1 exact up to 2^-? ; fine for r>=2^-16
fma_v = (L * np.sqrt(f)).astype(np.float32)
plain = (L * np.sqrt((np.float32(1) + r * r).astype(np.float32))).astype(np.float32)
hyp = np.hypot(re, im)
print(
    np.__version__,
    "fma-diff",
    (a != fma_v).sum(),
    "plain-diff",
    (a != plain).sum(),
    "hypot-diff",
    (a != hyp).sum(),
)
