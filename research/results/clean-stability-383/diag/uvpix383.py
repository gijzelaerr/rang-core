# SPDX-License-Identifier: MIT
"""#383 section 7.3 (post hoc): the restored difference of two seeds, D G
(see uv383.py), split by the PSF's response |T|/G and transformed back:
its value at the std map's worst pixel and its rms on pixels at >= 1000 and
100-1000 sigma.  python uvpix383.py DIR REF RUN ..."""
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits


def pl(p):
    d = fits.getdata(p).astype(np.float64)
    return d.reshape(d.shape[-2:])


d, ref = Path(sys.argv[1]), sys.argv[2]
h = fits.getheader(d / f"{ref}-MFS-image.fits")
psf = pl(d / f"{ref}-MFS-psf.fits")
n = psf.shape[0]
cy, cx = np.unravel_index(np.argmax(psf), psf.shape)
T = np.abs(np.fft.fft2(np.fft.ifftshift(np.roll(np.roll(psf / psf.max(), n // 2 - cy, 0), n // 2 - cx, 1))))
pix = abs(h["CDELT1"])
smaj, smin = h["BMAJ"] / pix / 2.3548, h["BMIN"] / pix / 2.3548
pa = np.deg2rad(h["BPA"])
y, x = np.mgrid[:n, :n] - n // 2
u = -x * np.sin(pa) + y * np.cos(pa)
v = x * np.cos(pa) + y * np.sin(pa)
G = np.fft.fft2(np.fft.ifftshift(np.exp(-0.5 * ((u / smaj) ** 2 + (v / smin) ** 2))))
ratio = T / np.maximum(np.abs(G), 1e-300)
r0 = pl(d / f"{ref}-MFS-image.fits")
res0 = pl(d / f"{ref}-MFS-residual.fits")
sig = 1.4826 * np.median(np.abs(res0 - np.median(res0)))
top, mid = r0 >= 1000 * sig, (r0 >= 100 * sig) & (r0 < 1000 * sig)
py, px = 2224, 2618
m0 = pl(d / f"{ref}-MFS-model.fits")
for run in sys.argv[2 + 1 :]:
    D = np.fft.fft2(pl(d / f"{run}-MFS-model.fits") - m0)
    full = np.real(np.fft.ifft2(D * G))
    dI = pl(d / f"{run}-MFS-image.fits") - r0
    print(f"{run} - {ref}: model*beam at ({py},{px}) {full[py, px] / sig:+.2f} sigma (restored difference {dI[py, px] / sig:+.2f})")
    for lo, hi in [(0, 0.1), (0.1, 0.5), (0.5, np.inf)]:
        part = np.real(np.fft.ifft2(np.where((ratio >= lo) & (ratio < hi), D * G, 0)))
        print(f"  |T|/G in [{lo}, {hi}): at the pixel {part[py, px] / sig:+.2f} sigma; rms >= 1000 sigma {np.sqrt(np.mean(part[top] ** 2)) / sig:.3f}, 100-1000 sigma {np.sqrt(np.mean(part[mid] ** 2)) / sig:.3f}")
