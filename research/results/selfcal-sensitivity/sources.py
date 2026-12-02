# SPDX-License-Identifier: MIT
"""The 12 brightest peaks of the dev-img-3k image at their positions in dev-smoke's
images, in units of each image's MAD sigma (research/selfcal-sensitivity.md)."""

import numpy as np
from astropy.io import fits
from astropy.wcs import WCS

D = "D:/rang/tmp/20261202-selfcal-sensitivity/"


def load(d, k="image"):
    f = fits.open(d + f"/image-MFS-{k}.fits")[0]
    return np.squeeze(f.data).astype(float), WCS(f.header).celestial, f.header


a, wa, h = load(D + "runs-3k/off")
print("3k", h["BMAJ"] * 3600, h["BMIN"] * 3600, h.get("CRVAL3", ""))
b = a.copy()
pk = []
for _ in range(12):
    i = np.unravel_index(b.argmax(), b.shape)
    pk.append((i, b[i]))
    y, x = i
    b[max(0, y - 20) : y + 21, max(0, x - 20) : x + 21] = 0
for name, d, k in [
    ("img dirty", "runs-image/off", "dirty"),
    ("img rest", "runs-image/off", "image"),
    ("final dirty", "runs/off", "dirty"),
    ("final rest", "runs/off", "image"),
]:
    c, wc, hc = load(D + d, k)
    s = 1.4826 * np.median(abs(c - np.median(c)))
    out = []
    for (y, x), v in pk:
        ra, dec = wa.pixel_to_world_values(x, y)
        X, Y = wc.world_to_pixel_values(ra, dec)
        X, Y = round(float(X)), round(float(Y))
        if 3 < X < 1532 and 3 < Y < 1532:
            out.append(round(float(c[Y - 3 : Y + 4, X - 3 : X + 4].max() / s), 1))
    print(
        name,
        "beam",
        hc.get("BMAJ", 0) * 3600,
        hc.get("BMIN", 0) * 3600,
        "sigma mJy",
        s * 1e3,
        "max/min sigma",
        c.max() / s,
        c.min() / s,
        out,
    )
print([round(v * 1e3, 1) for _, v in pk])
