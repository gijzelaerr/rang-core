# SPDX-License-Identifier: MIT
"""README section 6: the synthetic 94-channel cube (353-375 km/s channels, as the ESO 137 cut)
for the cloud check of arm F against rang at 1,000 km/s. Writes cube.fits in the working directory."""

import numpy as np
from astropy.io import fits

nchan, n = 94, 48
f0 = 1.3e9
df = -1.53e6  # descending, ~353 km/s per channel
f = f0 + df * np.arange(nchan)
rng = np.random.default_rng(192)
yy, xx = np.mgrid[:n, :n]
amp = 1 + 5 * np.exp(-((xx - 20) ** 2 + (yy - 25) ** 2) / 50)
alpha = rng.uniform(-1.2, 0.2, (n, n))
cube = (
    amp[None] * (f[:, None, None] / 1.3e9) ** alpha[None]
    + 0.3 * np.sin(f[:, None, None] / 3e7)[...]
)
cube += rng.normal(0, 0.05, cube.shape)
cube[40:44, 20:24, 20:24] += 2.0  # a line
cube[10, 5, 5] = np.nan
h = fits.Header()
h["CTYPE1"] = "RA---SIN"
h["CRVAL1"] = 150.0
h["CDELT1"] = -1e-4
h["CRPIX1"] = 24
h["CUNIT1"] = "deg"
h["CTYPE2"] = "DEC--SIN"
h["CRVAL2"] = 2.0
h["CDELT2"] = 1e-4
h["CRPIX2"] = 24
h["CUNIT2"] = "deg"
h["CTYPE3"] = "FREQ"
h["CRVAL3"] = f0
h["CDELT3"] = df
h["CRPIX3"] = 1
h["CUNIT3"] = "Hz"
h["SPECSYS"] = "TOPOCENT"
h["BUNIT"] = "Jy/beam"
fits.PrimaryHDU(cube.astype(np.float32), h).writeto("cube.fits")
