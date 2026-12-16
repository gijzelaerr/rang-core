# SPDX-License-Identifier: MIT
"""#383 section 7.3 (post hoc): in which spatial frequencies two seeds'
models differ. D = FFT of the MFS model difference, T = FFT of the MFS PSF
(peak 1), G = FFT of the restoring beam (Gaussian, peak 1, from the image
header). The restored images differ by D G, the residuals by D T. Prints
the share of sum |D G|^2 (and of sum |D T|^2) in bins of |T| / G, the PSF's
response relative to the clean beam's.  python uv383.py DIR REF RUN ..."""
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits


def pl(p):
    d = fits.getdata(p).astype(np.float64)
    return d.reshape(d.shape[-2:])


d = Path(sys.argv[1])
ref = sys.argv[2]
h = fits.getheader(d / f"{ref}-MFS-image.fits")
psf = pl(d / f"{ref}-MFS-psf.fits")
n = psf.shape[0]
cy, cx = np.unravel_index(np.argmax(psf), psf.shape)
T = np.fft.fft2(np.fft.ifftshift(np.roll(np.roll(psf / psf.max(), n // 2 - cy, 0), n // 2 - cx, 1)))
pix = abs(h["CDELT1"])
smaj, smin = (h["BMAJ"] / pix, h["BMIN"] / pix)
smaj, smin = smaj / 2.3548, smin / 2.3548
pa = np.deg2rad(h["BPA"])
y, x = np.mgrid[: n, : n] - n // 2
# Position angle from north (+y) towards east (-x in RA order; the sign does not
# change |G| enough to matter for the bins below, both orientations checked).
u = -x * np.sin(pa) + y * np.cos(pa)
v = x * np.cos(pa) + y * np.sin(pa)
g = np.exp(-0.5 * ((u / smaj) ** 2 + (v / smin) ** 2))
G = np.abs(np.fft.fft2(np.fft.ifftshift(g)))
Ta = np.abs(T)
ratio = Ta / np.maximum(G, 1e-300)
bins = [0, 0.01, 0.1, 0.5, np.inf]
m0 = pl(d / f"{ref}-MFS-model.fits")
from scipy import ndimage

r0 = pl(d / f"{ref}-MFS-image.fits")
res0 = pl(d / f"{ref}-MFS-residual.fits")
sig = 1.4826 * np.median(np.abs(res0 - np.median(res0)))
parts = {}
for lo in (5, 100):
    parts[f"model where restored >= {lo} sigma (grown 5 px)"] = ndimage.binary_dilation(r0 >= lo * sig, iterations=5)
for run in sys.argv[3:]:
    dm = pl(d / f"{run}-MFS-model.fits") - m0
    dr = pl(d / f"{run}-MFS-residual.fits") - res0
    reg = parts["model where restored >= 5 sigma (grown 5 px)"]
    print(f"{run} - {ref}: residual difference rms {np.sqrt(np.mean(dr[reg] ** 2)) / sig:.3f} sigma in the 5-sigma region, {np.sqrt(np.mean(dr[~reg] ** 2)) / sig:.3f} outside")
    for name, mk in [("all", None)] + list(parts.items()) + [("model outside the 5-sigma region", ~parts["model where restored >= 5 sigma (grown 5 px)"])]:
        print(f" {name}:")
        sub = dm if mk is None else np.where(mk, dm, 0.0)
        D = np.fft.fft2(sub)
        pg = np.abs(D * G) ** 2
        pt = np.abs(D * Ta) ** 2
        print(f"  sum|DG|^2 / sum|DT|^2 = {pg.sum() / pt.sum():.2f}; sum|dmodel| {np.abs(sub).sum():.3e} Jy, |sum dmodel| {abs(sub.sum()):.3e} Jy")
        for lo, hi in zip(bins[:-1], bins[1:]):
            m = (ratio >= lo) & (ratio < hi) & (G > 1e-3)
            print(f"   |T|/G in [{lo}, {hi}): uv cells {m.mean():.4f}, share of |DG|^2 {pg[m].sum() / pg.sum():.3f}, of |DT|^2 {pt[m].sum() / pt.sum():.3f}")
