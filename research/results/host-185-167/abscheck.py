# SPDX-License-Identifier: MIT
"""Issue #185: what NumPy's complex64 `np.abs` computes in the Tricolour
oracle image (NumPy 2.0.2), against libm's `hypotf` and two closed forms,
under the CPU features NumPy dispatches to (`NPY_DISABLE_CPU_FEATURES`).
Run in `rang-tricolour:0.2.1-e1` (research/host-185-167.md section 1)."""

import os

import numpy as np

rng = np.random.default_rng(1)
z = (rng.standard_normal(1_000_003) + 1j * rng.standard_normal(1_000_003)).astype(
    np.complex64
) * np.float32(7)
a = np.abs(z)
h = np.hypot(z.real, z.imag)
re, im = np.abs(z.real), np.abs(z.imag)
L, S = np.maximum(re, im), np.minimum(re, im)
r = (S / L).astype(np.float32)
fma = (L * np.sqrt((r.astype(np.float64) * r + 1).astype(np.float32))).astype(
    np.float32
)
plain = (L * np.sqrt(np.float32(1) + r * r)).astype(np.float32)
print(
    os.environ.get("NPY_DISABLE_CPU_FEATURES", "-"),
    "n",
    z.size,
    "abs!=hypotf",
    int((a != h).sum()),
    "abs!=fma-formula",
    int((a != fma).sum()),
    "abs!=plain-formula",
    int((a != plain).sum()),
)
from numpy._core._multiarray_umath import __cpu_features__ as f

print("AVX2", f.get("AVX2"), "FMA3", f.get("FMA3"), "AVX512F", f.get("AVX512F"))
