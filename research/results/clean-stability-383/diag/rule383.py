# SPDX-License-Identifier: MIT
"""#383 section 7.2, D2's rule: the capped seed set's four measures in the
uncapped run's sigma (17.8 uJy), against the uncapped figures of section 6.

    python rule383.py D2_DIR K UNCAPPED_DIR > rule.json
"""

import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits

SIGMA_U = 1.777060693302701e-05  # host/eso137/where.json sigma_mad
# The uncapped figures come from host/eso137/stability.json and where.json.


def plane(p):
    with fits.open(p) as h:
        d = np.asarray(h[0].data, dtype=np.float64)
    return d.reshape(d.shape[-2:])


def measures(std, r0, fluxes, sigma):
    snr = r0 / sigma
    finite = std[np.isfinite(std)]
    mid = (snr >= 100) & (snr < 1000)
    top = snr >= 1000
    return {
        "net_flux_sd_jy": float(np.std(fluxes)),
        "std_p99_sigma": float(np.percentile(finite, 99) / sigma),
        "std_median_100_1000_sigma": float(np.median(std[mid]) / sigma),
        "std_median_above_1000_sigma": float(np.median(std[top]) / sigma),
        "std_max_sigma": float(finite.max() / sigma),
        "pixels_100_1000": int(mid.sum()),
        "pixels_above_1000": int(top.sum()),
    }


def main(d, k, uncapped_dir):
    d, u = Path(d), Path(uncapped_dir)
    std = plane(d / "stability-std.fits")
    r0 = plane(d / "run-0-MFS-image.fits")
    rep = json.loads((d / "stability.json").read_text())
    capped = measures(std, r0, [r["model_flux"] for r in rep["runs"]], SIGMA_U)
    us = json.loads((u / "stability.json").read_text())
    uw = json.loads((u / "where.json").read_text())
    bins = {tuple(b["restored_sigma_bin"]): b for b in uw["by_brightness"]}
    unc = {
        "net_flux_sd_jy": float(np.std([r["model_flux"] for r in us["runs"]])),
        "std_p99_sigma": us["restored"]["std_p99_sigma"],
        "std_median_100_1000_sigma": bins[(100, 1000)]["std_median_sigma"],
        "std_median_above_1000_sigma": bins[(1000, None)]["std_median_sigma"],
        "std_max_sigma": us["restored"]["std_max_sigma"],
    }
    keys = [
        "net_flux_sd_jy",
        "std_p99_sigma",
        "std_median_100_1000_sigma",
        "std_median_above_1000_sigma",
    ]
    ratios = {k_: capped[k_] / unc[k_] for k_ in keys}
    if all(r <= 0.5 for r in ratios.values()):
        verdict = "H2 supported: the 414 px scale drives the spread"
    elif all(0.67 <= r <= 1.5 for r in ratios.values()):
        verdict = "H2 rejected as the driver"
    else:
        verdict = "inconclusive"
    return {
        "sigma_uncapped": SIGMA_U,
        "capped": capped,
        "uncapped": unc,
        "ratios": ratios,
        "max_ratio_descriptive": capped["std_max_sigma"] / unc["std_max_sigma"],
        "verdict": verdict,
    }


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1], int(sys.argv[2]), sys.argv[3]), indent=1))
