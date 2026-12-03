# SPDX-License-Identifier: MIT
"""The 12 positions of results/dev-smoke-source/score.json in a run's images:
sources.py OUT.json NAME=IMAGE_DIR ... (each with image-MFS-{image,model}.fits)"""

import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits
from astropy.wcs import WCS

ref = Path(__file__).resolve().parents[1] / "dev-smoke-source/score.json"
peaks = json.loads(ref.read_text())["positions_ra_dec_mjy"]
res = {"reference_mjy": [round(p[2], 1) for p in peaks]}
for item in sys.argv[2:]:
    name, d = item.split("=", 1)
    with fits.open(Path(d) / "image-MFS-image.fits") as h:
        c, w = np.squeeze(h[0].data).astype(float), WCS(h[0].header).celestial
    m = fits.getdata(Path(d) / "image-MFS-model.fits").astype(float)
    s = 1.4826 * np.median(abs(c - np.median(c)))
    v = []
    for ra, dec, _ in peaks:
        x, y = (round(float(q)) for q in w.world_to_pixel_values(ra, dec))
        v.append(float(c[y - 3 : y + 4, x - 3 : x + 4].max()))
    res[name] = {
        "sigma_mad_mjy": round(s * 1e3, 4),
        "mjy": [round(q * 1e3, 1) for q in v],
        "snr_min_max": [round(min(v) / s, 1), round(max(v) / s, 1)],
        "model_net_abs_jy": [round(float(m.sum()), 4), round(float(abs(m).sum()), 4)],
    }
Path(sys.argv[1]).write_text(json.dumps(res, indent=1) + "\n")
print(json.dumps(res, indent=1))
