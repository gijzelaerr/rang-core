# SPDX-License-Identifier: MIT
"""T1 of research/tricolour-exact-185.md: the pocketfft port against NumPy.

Run with the repo's `python/` on PYTHONPATH (and an extension built from the
branch): `python pfcheck.py [seed]`. Prints the lengths with differing values.
"""

import sys

import numpy as np

from rang import core

LENGTHS = [
    1, 2, 3, 4, 5, 6, 8, 9, 10, 12, 15, 16, 24, 25, 27, 30, 32, 40, 45, 48,
    60, 64, 100, 120, 125, 128, 240, 256, 500, 512, 1000, 1024, 2048, 3000,
    3840, 4000, 4096, 8192, 32768,
]  # fmt: skip


def main(seed):
    ext = core.extension()
    rng = np.random.default_rng(seed)
    bad = {}
    for n in LENGTHS:
        for _ in range(3):
            scale = rng.uniform(0.01, 100)
            x = rng.standard_normal(n) + 1j * rng.standard_normal(n)
            x = (x * scale).astype(np.complex64)
            # np.fft.ifft on complex64: float loop, fct = float32(1/n)
            got = x.copy()
            ext.pocketfft_c32(got.view(np.float32), float(np.float32(1.0 / n)), False)
            b1 = int((got != np.fft.ifft(x)).sum())
            # np.fft.fft on complex64: double loop, fct = 1, rounded
            gotf = x.astype(np.complex128)
            ext.pocketfft_c64(gotf.view(np.float64), 1.0, True)
            b2 = int((gotf.astype(np.complex64) != np.fft.fft(x)).sum())
            if b1 or b2:
                bad[n] = (b1, b2)
    print(f"numpy {np.__version__} seed {seed}: differing (ifft, fft):", bad or "none")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 0))
