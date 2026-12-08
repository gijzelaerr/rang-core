# SPDX-License-Identifier: MIT
"""posdiff.py: source centroids in two dirty images per plane (research/v5-obit.md 12, conversion check).

    posdiff.py MFIMAGE_RUN WSCLEAN_RUN SOURCES_JSON

Flux-weighted 5 x 5 centroids (V5 check (b)'s estimator) of the six frozen pilot sources in the
MFImage cube planes (sub-bands) and WSClean's sub-band dirty images; offsets in arcsec and the
radial component. A wrong frequency axis or uvw scaling in the MS -> Obit conversion would give
radial offsets growing with distance from the phase centre and changing across sub-bands.
"""

import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits
from astropy.wcs import WCS


def cen(img, w, ra, dec):
    x, y = w.all_world2pix([[ra, dec]], 0)[0]
    xi, yi = round(x), round(y)
    sub = img[yi - 4 : yi + 5, xi - 4 : xi + 5]
    py, px = np.unravel_index(np.argmax(sub), sub.shape)
    yi, xi = yi - 4 + py, xi - 4 + px
    s = np.clip(img[yi - 2 : yi + 3, xi - 2 : xi + 3], 0, None)
    yy, xx = np.mgrid[yi - 2 : yi + 3, xi - 2 : xi + 3]
    return w.all_pix2world([[np.sum(xx * s) / s.sum(), np.sum(yy * s) / s.sum()]], 0)[0]


o, wr, srcs = (
    Path(sys.argv[1]),
    Path(sys.argv[2]),
    json.loads(Path(sys.argv[3]).read_text())["pilot-512"]["sources"],
)
h = fits.open(next(f for f in o.glob("*.fits") if f.name.endswith("I.fits")))[0]
od = h.data[0]
ow = WCS(h.header).celestial
out = []
for k in range(8):
    wh = fits.open(wr / f"w-{k:04d}-dirty.fits")[0]
    ww = WCS(wh.header).celestial
    for i, s in enumerate(srcs):
        a = cen(od[2 + k], ow, s["ra_deg"], s["dec_deg"])
        b = cen(wh.data[0, 0], ww, s["ra_deg"], s["dec_deg"])
        dd = a - b
        dd[0] = (dd[0] + 180.0) % 360.0 - 180.0  # RA wrap between the two headers
        d = dd * [np.cos(np.radians(b[1])), 1] * 3600
        c = np.array([wh.header["CRVAL1"], wh.header["CRVAL2"]])
        r = (b - c) * [np.cos(np.radians(b[1])), 1]
        rad = float(np.dot(d, r) / np.linalg.norm(r))
        out.append(
            {
                "plane": k,
                "src": i,
                "dist_deg": float(np.linalg.norm(r)),
                "dx_arcsec": float(d[0]),
                "dy_arcsec": float(d[1]),
                "radial_arcsec": rad,
            }
        )
print(json.dumps(out, indent=0))
