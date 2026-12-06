# SPDX-License-Identifier: MIT
"""smooth.py IN.fits OUT.fits FWHM_ARCSEC: a restored image smoothed for a wide mask.

Convolves the first plane with a round Gaussian of the given FWHM (quadrature
difference with the restoring beam is not taken: the result is the image as
seen FWHM wider) and writes it with the input's header, for
`rang-core mask OUT.fits -t 4 -b 400` (research/wide-mask.md).
"""

import sys

import numpy as np
from astropy.io import fits
from scipy import ndimage


def main(src, dst, fwhm):
    with fits.open(src) as hdul:
        head = hdul[0].header
        data = np.asarray(hdul[0].data, np.float64)
    cell = abs(head["CDELT2"]) * 3600
    plane = data.reshape(-1, *data.shape[-2:])[0]
    smooth = ndimage.gaussian_filter(plane, fwhm / cell / 2.3548200450309493)
    fits.writeto(
        dst, smooth.astype(np.float32).reshape(data.shape), head, overwrite=True
    )


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], float(sys.argv[3]))
