"""divtest.py OUT.npz: the recipe's arithmetic (calibrate's V/(g_p g_q*), average's weighted mean)
on fixed random inputs, kept in double precision, to compare hosts bit for bit."""

import sys

import numpy as np
from numpy._core._multiarray_umath import __cpu_features__ as f

print(
    np.__version__,
    "AVX512F",
    f.get("AVX512F"),
    "AVX512_SKX",
    f.get("AVX512_SKX"),
    "AVX2",
    f.get("AVX2"),
)
rng = np.random.default_rng(1)
n = 2_000_000
d = (rng.normal(size=n) + 1j * rng.normal(size=n)).astype(np.complex64)
g = rng.normal(0.75, 0.1, n) * np.exp(1j * rng.uniform(-3, 3, n))
q = rng.normal(0.75, 0.1, n) * np.exp(1j * rng.uniform(-3, 3, n))
prod = g * np.conj(q)
div = d / prod
w2 = np.abs(prod) ** 2
c64 = div.astype(np.complex64)
w = rng.uniform(0.5, 2.0, (n // 2, 2))
dd = c64.reshape(n // 2, 2)
total = w.sum(axis=1)
mean = (dd * w).sum(axis=1) / total
np.savez(
    sys.argv[1],
    prod=prod,
    div=div,
    w2=w2,
    c64=c64,
    mean=mean,
    mean64=mean.astype(np.complex64),
)
