# SPDX-License-Identifier: MIT
"""#541 host run: single - dual model flux per source, for GeMClean and WSClean 3.7.

    python srcsplit.py SOURCES.json OUT.json NAME=PRE ...

SOURCES.json is #430 R0's post/sources.json (PyBDSF on K, within 0.95 deg, >= 10
sigma). For each source, the MFS model flux of each image in a disc of radius
R_PX (14 px = 28", about one restoring-beam major axis) around K's position,
binned by K's PyBDSF flux in flux-cause.md's five bins; the remainder is the
model flux within 0.95 deg not in any disc. Also, per bin, how many sources have
no dual model component in their disc (dual never cleaned them).
"""

import json
import sys

import numpy as np
from astropy.io import fits
from astropy.wcs import WCS

R_PX = 14
EDGES = [0.0, 0.98e-3, 1.63e-3, 3.88e-3, 14.5e-3, 1e9]


def main(src, out, *named):
    pre = dict(n.split("=", 1) for n in named)
    srcs = json.load(open(src))["sources"]
    models = {}
    for k, p in pre.items():
        with fits.open(f"{p}-MFS-model.fits") as h:
            models[k] = np.asarray(h[0].data, float).squeeze()
            hd = h[0].header
    w = WCS(hd).celestial
    ny, nx = next(iter(models.values())).shape
    yy, xx = np.mgrid[:ny, :nx]
    r = np.hypot(xx - hd["CRPIX1"] + 1, yy - hd["CRPIX2"] + 1) * abs(hd["CDELT2"])
    inr = r <= 0.95
    covered = np.zeros((ny, nx), bool)
    rows = []
    for s in srcs:
        x, y = w.world_to_pixel_values(s["ra_deg"], s["dec_deg"])
        x0, y0 = int(round(float(x))), int(round(float(y)))
        sl = (slice(max(y0 - R_PX, 0), y0 + R_PX + 1), slice(max(x0 - R_PX, 0), x0 + R_PX + 1))
        disc = (xx[sl] - x) ** 2 + (yy[sl] - y) ** 2 <= R_PX**2
        covered[sl] |= disc
        rows.append({"k": s["k_total_flux_jy"], **{k: float(m[sl][disc].sum()) for k, m in models.items()},
                     **{f"n_{k}": int(np.count_nonzero(m[sl][disc])) for k, m in models.items()}})
    res = {"r_px": R_PX, "n_sources": len(rows), "bins": []}
    for lo, hi in zip(EDGES[:-1], EDGES[1:]):
        b = [q for q in rows if lo <= q["k"] < hi]
        e = {"k_flux_mjy": [lo * 1e3, min(hi, 1) * 1e3], "n": len(b), "k_sum_jy": sum(q["k"] for q in b)}
        for k in pre:
            e[f"{k}_jy"] = sum(q[k] for q in b)
            e[f"{k}_no_component"] = sum(1 for q in b if q[f"n_{k}"] == 0)
        res["bins"].append(e)
    rest = inr & ~covered
    res["outside_discs_jy"] = {k: float(m[rest].sum()) for k, m in models.items()}
    res["within_095_jy"] = {k: float(m[inr].sum()) for k, m in models.items()}
    open(out, "w").write(json.dumps(res, indent=1) + "\n")
    for e in res["bins"]:
        print(json.dumps(e))
    print("outside discs", res["outside_discs_jy"])


if __name__ == "__main__":
    main(*sys.argv[1:])
