# SPDX-License-Identifier: MIT
"""The FITS mask of the S3 replays in s3-f32.sh: a disc of 1,000 pixels at the
centre of the 4096 x 4096 grid, with the header of a dumped image."""

import sys

import numpy as np
from astropy.io import fits

header = fits.getheader(sys.argv[1])
shape = fits.getdata(sys.argv[1]).shape
n = 4096
y, x = np.ogrid[:n, :n]
disc = (x - n / 2) ** 2 + (y - n / 2) ** 2 < 1000**2
fits.writeto(
    sys.argv[2], disc.astype(np.float32).reshape(shape), header, overwrite=True
)
