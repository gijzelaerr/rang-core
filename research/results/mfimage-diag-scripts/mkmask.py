# SPDX-License-Identifier: MIT
"""mkmask.py: a WSClean CLEAN mask that is 1 inside MFImage's imaged circle (research/v5-obit.md 12).

    mkmask.py GRID_IMAGE.fits RADIUS_DEG OUT.fits

MFImage's fly's-eye facets cover a circle of radius FOV (the V5 input: 1.7067 deg for the
pilot) around the phase centre; WSClean images the whole 4096^2 square. The mask restricts
WSClean's CLEAN to that circle (angular distance from CRVAL, on the image's own WCS).
"""

import sys

import numpy as np
from astropy.coordinates import SkyCoord
from astropy.io import fits
from astropy.wcs import WCS

h = fits.open(sys.argv[1])[0]
r = float(sys.argv[2])
w = WCS(h.header).celestial
ny, nx = h.data.shape[-2:]
yy, xx = np.mgrid[0:ny, 0:nx]
ra, dec = w.all_pix2world(xx, yy, 0)
c0 = SkyCoord(h.header["CRVAL1"], h.header["CRVAL2"], unit="deg")
sep = SkyCoord(ra, dec, unit="deg").separation(c0).deg
m = (sep <= r).astype(np.float32)
out = np.zeros_like(h.data, dtype=np.float32)
out[...] = m
fits.PrimaryHDU(out, h.header).writeto(sys.argv[3], overwrite=True)
print(f"mask {sys.argv[3]}: {int(m.sum())} of {m.size} px inside {r} deg")
