# SPDX-License-Identifier: MIT
"""radial_noise.py: noise (1.4826 MAD) of each plane in rings around the brightest MFS pixel,
inside the frozen pilot noise mask. Post hoc diagnostic for research/v5-obit.md 12.8.

    radial_noise.py NOISE_MASK.fits RUN_DIR [RUN_DIR ...] > radial.json
"""

from __future__ import annotations

import json
import sys
from itertools import pairwise
from pathlib import Path

import numpy as np
from astropy.io import fits
from astropy.wcs import WCS

sys.path.insert(0, str(Path(__file__).parent))
from diag_measure import planes

RINGS = [0.0, 0.1, 0.25, 0.5, 0.8, 1.2, 3.0]  # deg


def main() -> None:
    mh = fits.open(sys.argv[1])[0]
    mw = WCS(mh.header).celestial
    mask = np.squeeze(mh.data) > 0
    out = {"rings_deg": RINGS, "runs": {}}
    for run in sys.argv[2:]:
        pl = planes(Path(run))[0]
        mfs = next(p for p in pl if p[0] == "MFS")
        w = WCS(mfs[2]).celestial
        iy, ix = np.unravel_index(np.nanargmax(mfs[1]), mfs[1].shape)
        c = w.pixel_to_world(ix, iy)
        my, mx = np.nonzero(mask)
        sky = mw.pixel_to_world(mx, my)
        r = c.separation(sky).deg
        px, py = w.world_to_pixel(sky)
        px, py = np.round(px).astype(int), np.round(py).astype(int)
        rec = {}
        for label, img, _h, _f in pl:
            ok = (px >= 0) & (py >= 0) & (px < img.shape[1]) & (py < img.shape[0])
            v = np.full(r.shape, np.nan)
            v[ok] = img[py[ok], px[ok]]
            row = []
            for a, b in pairwise(RINGS):
                s = v[(r >= a) & (r < b)]
                s = s[np.isfinite(s)]
                row.append(
                    float(1.4826 * np.median(np.abs(s - np.median(s))))
                    if s.size > 100
                    else None
                )
            rec[label] = row
        out["runs"][Path(run).name] = {
            "peak_ra_dec": [c.ra.deg, c.dec.deg],
            "mad_jy": rec,
        }
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
