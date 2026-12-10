# SPDX-License-Identifier: MIT
"""cubical-oracle: two final MFS images of the same field, A against B.

    python imgdiff.py PRE_A PRE_B OUT.json [RADIUS_DEG]

Within RADIUS_DEG (0.95) of the image centre: robust rms (1.4826 MAD) of each
residual, rms of the restored difference A - B and its ratio to B's residual
rms, peak of each restored image, and the summed MFS model of each.
"""

import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits


def _img(path):
    with fits.open(path) as h:
        return np.asarray(h[0].data, float).squeeze(), h[0].header


def _rrms(v):
    return float(1.4826 * np.median(np.abs(v - np.median(v))))


def main(pa, pb, out, radius="0.95"):
    ia, hd = _img(f"{pa}-MFS-image.fits")
    ib, _ = _img(f"{pb}-MFS-image.fits")
    ra, _ = _img(f"{pa}-MFS-residual.fits")
    rb, _ = _img(f"{pb}-MFS-residual.fits")
    ma, _ = _img(f"{pa}-MFS-model.fits")
    mb, _ = _img(f"{pb}-MFS-model.fits")
    ny, nx = ia.shape
    y, x = np.mgrid[:ny, :nx]
    r = np.hypot(x - hd["CRPIX1"] + 1, y - hd["CRPIX2"] + 1) * abs(hd["CDELT2"])
    m = r <= float(radius)
    d = ia - ib
    res = {
        "a": pa, "b": pb, "radius_deg": float(radius),
        "resid_rrms_a": _rrms(ra[m]), "resid_rrms_b": _rrms(rb[m]),
        "resid_rrms_ratio": _rrms(ra[m]) / _rrms(rb[m]),
        "diff_rms": float(np.sqrt(np.mean(d[m] ** 2))), "diff_rrms": _rrms(d[m]),
        "diff_max_abs": float(np.abs(d[m]).max()),
        "peak_a": float(ia[m].max()), "peak_b": float(ib[m].max()),
        "model_sum_a": float(ma.sum()), "model_sum_b": float(mb.sum()),
    }  # fmt: skip
    res["diff_rms_over_resid_b"] = res["diff_rms"] / res["resid_rrms_b"]
    res["peak_ratio"] = res["peak_a"] / res["peak_b"]
    res["model_sum_ratio"] = res["model_sum_a"] / res["model_sum_b"]
    Path(out).write_text(json.dumps(res, indent=1))
    print(json.dumps(res))


if __name__ == "__main__":
    main(*sys.argv[1:])
