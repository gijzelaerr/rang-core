# SPDX-License-Identifier: MIT
"""Section 4's measures: score.py SCRATCH OUT.json ARM... (needs R3k and arms/R)"""

import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits
from astropy.wcs import WCS

S, out, arms = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:]


def load(path):
    with fits.open(path) as h:
        return np.squeeze(h[0].data).astype(float), WCS(h[0].header).celestial


def mad(c):
    return 1.4826 * np.median(abs(c - np.median(c)))


# the 12 brightest peaks, as selfcal-sensitivity's sources.py picks them
a, wa = load(S / "R3k/image-MFS-image.fits")
b, peaks = a.copy(), []
for _ in range(12):
    y, x = np.unravel_index(b.argmax(), b.shape)
    ra, dec = wa.pixel_to_world_values(x, y)
    peaks.append([float(ra), float(dec), float(b[y, x] * 1e3)])
    b[max(0, y - 20) : y + 21, max(0, x - 20) : x + 21] = 0

ref, _ = load(S / "arms/R/image/ILTJ153010/image-MFS-dirty.fits")
n = len(ref)
sel = slice(int(n * 0.2), int(n * 0.8))
res = {"positions_ra_dec_mjy": peaks}
for arm in arms:
    d = S / "arms" / arm / "image/ILTJ153010"
    r = {}
    for kind in ("dirty", "image"):
        c, w = load(d / f"image-MFS-{kind}.fits")
        s = mad(c)
        snr, jy = [], []
        for ra, dec, _ in peaks:
            x, y = w.world_to_pixel_values(ra, dec)
            x, y = round(float(x)), round(float(y))
            if 3 < x < n - 4 and 3 < y < n - 4:
                m = c[y - 3 : y + 4, x - 3 : x + 4].max()
                snr.append(round(float(m / s), 1))
                jy.append(round(float(m * 1e3), 2))
        r[kind] = {
            "sigma_mad_mjy": s * 1e3,
            "max_sigma": c.max() / s,
            "min_sigma": c.min() / s,
            "snr": snr,
            "mjy": jy,
            "n5": sum(v >= 5 for v in snr),
        }
        if kind == "dirty":
            r["r"] = float(
                np.corrcoef(c[sel, sel].ravel(), ref[sel, sel].ravel())[0, 1]
            )
    k, v = r["dirty"]["n5"], r["r"]
    r["verdict"] = (
        "present"
        if k >= 8 and v > 0.5
        else "absent"
        if k <= 2 and v < 0.1
        else "partial"
    )
    res[arm] = r
    print(arm, r["verdict"], f"r {v:.3f}", json.dumps(r["dirty"]), flush=True)
out.write_text(json.dumps(res, indent=1) + "\n")
