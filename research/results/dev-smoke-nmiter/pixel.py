# SPDX-License-Identifier: MIT
"""Post hoc diagnosis of pixel (767, 772) (section 11): pixel.py SCRATCH OUT.json
(reads deep/: the full-depth image stage, off and three G seeds)."""

import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits
from astropy.wcs import WCS

S = Path(sys.argv[1]) / "deep"
Y, X, C = 767, 772, 768
ref = Path(__file__).resolve().parents[1] / "dev-smoke-source/score.json"
peaks = json.loads(ref.read_text())["positions_ra_dec_mjy"]


def img(d, k):
    return np.squeeze(fits.getdata(S / d / f"image-MFS-{k}.fits")).astype(float)


h = fits.getheader(S / "off/image-MFS-image.fits")
w = WCS(h).celestial
sig = json.loads((S / "off/image-report.json").read_text())["run"]["residual_mad_sigma"]
off = {k: img("off", k) for k in ("image", "dirty", "model", "residual")}
box = (slice(Y - 8, Y + 9), slice(X - 8, X + 9))
res = {"sigma_mjy": sig * 1e3, "crpix": [h["CRPIX2"], h["CRPIX1"]]}
res["beam_pixels"] = [h["BMAJ"] / h["CDELT2"], h["BMIN"] / h["CDELT2"], h["BPA"]]
for k, v in off.items():
    q = v[box]
    y, x = np.unravel_index(q.argmax(), q.shape)
    res[f"off_{k}"] = {
        "at_pixel_mjy": v[Y, X] * 1e3,
        "at_centre_mjy": v[C, C] * 1e3,
        "box_peak_mjy": q.max() * 1e3,
        "box_peak_yx": [int(y + Y - 8), int(x + X - 8)],
    }
d = [
    float(np.hypot(*(np.array(w.world_to_pixel_values(ra, dec)) - [X, Y])))
    for ra, dec, _ in peaks
]
res["nearest_of_12_positions_pixels"] = min(d)
m = off["image"]
bright = m > 5 * sig
res["image_7x7_sigma"] = (m[Y - 3 : Y + 4, X - 3 : X + 4] / sig).round(0).tolist()
res["image_rank_of_pixel"] = int((m > m[Y, X]).sum())
res["bright_pixels"] = int(bright.sum())
for s in sorted(p.name for p in S.iterdir() if p.name.startswith("G_")):
    di, dm, dr = (
        img(s, "image") - m,
        img(s, "model") - off["model"],
        img(s, "residual") - off["residual"],
    )
    y, x = np.unravel_index(abs(di).argmax(), di.shape)
    n = (slice(Y - 12, Y + 13), slice(X - 12, X + 13))
    q = dm[n]
    top = np.argsort(-abs(q), axis=None)[:6]
    res[s] = {
        "max_at_yx": [int(y), int(x)],
        "diff_at_pixel_sigma": di[Y, X] / sig,
        "residual_diff_at_pixel_sigma": dr[Y, X] / sig,
        "model_diff_25x25_net_mjy": q.sum() * 1e3,
        "model_diff_25x25_abs_mjy": abs(q).sum() * 1e3,
        "largest_model_diffs_yx_mjy": [
            [int(i // 25 + Y - 12), int(i % 25 + X - 12), round(q.flat[i] * 1e3, 4)]
            for i in top
        ],
        "components_by_scale": [
            c["components"]
            for c in json.loads((S / s / "image-report.json").read_text())[
                "multiscale"
            ][0]["scales"]
        ],
    }
Path(sys.argv[2]).write_text(json.dumps(res, indent=1, default=float) + "\n")
print(json.dumps(res, default=float))
