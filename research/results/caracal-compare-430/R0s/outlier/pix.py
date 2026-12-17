# SPDX-License-Identifier: MIT
# caracal-compare-430 R0s: pixel read at the PyBDSF outlier's position in each arm's
# final MFS image. Usage: python pix.py R_PREFIX K_PREFIX Q_PREFIX
import sys

import numpy as np
from astropy.io import fits
from astropy.wcs import WCS

RA, DEC = 231.62664, 28.70028
for arm, pre in zip("RKQ", sys.argv[1:4], strict=True):
    with fits.open(pre + "-MFS-image.fits") as h:
        hd = h[0].header
        d = np.squeeze(h[0].data)
    pix = abs(hd["CDELT1"]) * 3600
    x, y = (round(float(c)) for c in WCS(hd).celestial.world_to_pixel_values(RA, DEC))
    out = [f'{arm} BMAJ {hd["BMAJ"] * 3600:.2f}" BMIN {hd["BMIN"] * 3600:.2f}"']
    out.append(f"pix@faint {d[y, x] * 1e3:.3f} mJy/b")
    n = int(30 / pix)  # brightest pixel within 30 arcsec: the 22 mJy neighbour
    sub = d[y - n : y + n + 1, x - n : x + n + 1]
    j, i = np.unravel_index(np.nanargmax(sub), sub.shape)
    dx, dy = i - n, j - n
    out.append(
        f'bright peak {sub[j, i] * 1e3:.2f} mJy/b at {np.hypot(dx, dy) * pix:.1f}"'
    )
    t = np.linspace(0, 1, 9)
    prof = [d[y + round(dy * f), x + round(dx * f)] * 1e3 for f in t]
    out.append("profile faint->bright " + " ".join(f"{v:.2f}" for v in prof))
    print(" | ".join(out))
