# SPDX-License-Identifier: MIT
"""#551 cut measures (research/shallow-mask-551.md, amendment 1) on the final
selfcal image of each arm. Usage: score551.py RUNROOT SEED... > score.json"""

import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits


def plane(path):
    return fits.getdata(path).squeeze().astype(np.float64)


def measures(final, truth):
    n = truth["size"]
    c = n // 2
    model = plane(final / "image-model.fits")
    resid = plane(final / "image-residual.fits")
    restored = plane(final / "image-image.fits")
    yy, xx = np.mgrid[0:n, 0:n]
    g = truth["gaussian"]
    # FITS pixel x grows with dx (the simulator's x = N/2 + dx).
    gx, gy = c + g["dx"], c + g["dy"]
    dist = np.hypot(xx - gx, yy - gy)
    inside = dist <= 2 * g["fwhm_px"]
    sigma = truth["sigma_jy"]
    true_in = g["flux"]
    found = 0
    bright = 0
    for dx, dy, f in truth["points"]:
        x, y = c + dx, c + dy
        if np.hypot(x - gx, y - gy) <= 2 * g["fwhm_px"]:
            true_in += f
        if f < 5 * sigma:
            continue
        bright += 1
        x0, y0 = round(x), round(y)
        win = restored[y0 - 2 : y0 + 3, x0 - 2 : x0 + 3]
        if abs(win.max() - f) <= 0.2 * f:
            found += 1
    return {
        "negative_model_jy": float(model[model < 0].sum()),
        "positive_model_jy": float(model[model > 0].sum()),
        "ring_rms_jy": float(np.sqrt(np.mean(resid[~inside] ** 2))),
        "recovered": found,
        "bright_points": bright,
        "extended_error_pct": float(
            100 * abs(model[inside].sum() - true_in) / g["flux"]
        ),
    }


def main(root, seeds):
    root = Path(root)
    out = {}
    for seed in seeds:
        truth = json.loads((root / f"s{seed}.truth.json").read_text(encoding="utf-8"))
        arms = {}
        for arm in "ABC":
            final = (
                root / f"out/s{seed}-{arm}/x.ms.rang-run/selfcal/GEMCLEAN_BENCH/final"
            )
            if final.is_dir():
                arms[arm] = measures(final, truth)
        if {"A", "C"} <= set(arms):
            a, cc = arms["A"], arms["C"]
            arms["pass"] = {
                "negative": cc["negative_model_jy"] >= 0.7 * a["negative_model_jy"],
                "ring": cc["ring_rms_jy"] <= 1.02 * a["ring_rms_jy"],
                "recovered": cc["recovered"] >= a["recovered"] - 2,
                "extended": cc["extended_error_pct"] <= a["extended_error_pct"] + 1.0,
            }
        out[str(seed)] = arms
    json.dump(out, sys.stdout, indent=1)
    print()


if __name__ == "__main__":
    main(sys.argv[1], [int(s) for s in sys.argv[2:]])
