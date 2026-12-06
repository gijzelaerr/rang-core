# SPDX-License-Identifier: MIT
"""Scores for research/selfcal-sensitivity.md (issue #68), section 4.

    score.py REF_DIR OUT.json RUN_DIR [RUN_DIR ...]

Each directory holds `image-MFS-{model,image,residual,dirty}.fits` and
`image-report.json`. Prints one line per run and writes OUT.json."""

import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits


def img(d, k):
    return np.squeeze(fits.getdata(d / f"image-MFS-{k}.fits")).astype(np.float64)


def mad(x):
    x = x[np.isfinite(x)]
    return 1.4826 * float(np.median(np.abs(x - np.median(x))))


def grow(mask, r):
    n = mask.shape[0]
    y, x = np.mgrid[:n, :n]
    y, x = np.minimum(y, n - y), np.minimum(x, n - x)
    disc = (x * x + y * y <= r * r).astype(float)
    f = np.fft.irfft2(np.fft.rfft2(mask.astype(float)) * np.fft.rfft2(disc), mask.shape)
    return f > 0.5


ref, out = Path(sys.argv[1]), Path(sys.argv[2])
runs = [Path(r) for r in sys.argv[3:]]
hdr = fits.getheader(ref / "image-MFS-image.fits")
bmaj = hdr["BMAJ"] / abs(hdr["CDELT1"])
m0, i0 = img(ref, "model"), img(ref, "image")
rep0 = json.loads((ref / "image-report.json").read_text())
sigma = rep0["run"]["residual_mad_sigma"]
src = grow(i0 > 5 * sigma, bmaj)
gauss = math.erfc(5 / math.sqrt(2)) / 2 * i0.size


def noise(x):
    s = mad(x)
    return {
        "mad_sigma": s,
        "rms": float(np.sqrt(np.mean(x**2))),
        "above_5_sigma": int((x > 5 * s).sum()),
        "below_-5_sigma": int((x < -5 * s).sum()),
        "max_over_sigma": float(x.max() / s),
        "min_over_sigma": float(x.min() / s),
    }


def one(d):
    m, i = img(d, "model"), img(d, "image")
    rep = json.loads((d / "image-report.json").read_text())
    r = rep["run"]
    ms = (rep.get("multiscale") or [{}])[0]
    dm = np.abs(m - m0)
    di = np.abs(i - i0)
    return {
        "dir": d.name,
        "model_sha256": hashlib.sha256(
            (d / "image-MFS-model.fits").read_bytes()
        ).hexdigest(),
        "net": float(m.sum()),
        "positive": float(m[m > 0].sum()),
        "negative": float(m[m < 0].sum()),
        "absolute": float(np.abs(m).sum()),
        "net_source_region": float(m[src].sum()),
        "absolute_source_region": float(np.abs(m[src]).sum()),
        "diff_absolute": float(dm.sum()),
        "diff_absolute_outside": float(dm[~src].sum()),
        "diff_net_source_region": float((m - m0)[src].sum()),
        "diff_net_outside": float((m - m0)[~src].sum()),
        "restored_max_diff_over_sigma": float(di.max() / sigma),
        "restored_max_diff_in_source_region": bool(src.flat[int(di.argmax())]),
        "restored_rms_diff_over_sigma": float(np.sqrt(np.mean(di**2)) / sigma),
        "components": r["components"],
        "major_cycles": r["major_cycles"],
        "stop": r.get("stop"),
        "residual_mad_sigma": r["residual_mad_sigma"],
        "sub_minor_loops": ms.get("sub_minor_loops"),
        "scales": [
            {
                k: s.get(k)
                for k in ("scale_pixels", "scale", "components", "flux", "flux_jy")
                if k in s
            }
            for s in ms.get("scales", [])
        ],
    }


rec = {
    "ref": str(ref),
    "beam_major_pixels": bmaj,
    "sigma_mad_report": sigma,
    "source_region_pixels": int(src.sum()),
    "source_region_fraction": float(src.mean()),
    "gaussian_expected_beyond_5_sigma_one_side_pixels": gauss,
    "dirty": noise(img(ref, "dirty")),
    "residual": noise(img(ref, "residual")),
    "runs": [one(d) for d in [ref, *runs]],
}
for r in rec["runs"]:
    print(
        f"{r['dir']:24s} S {r['net']:.6f} + {r['positive']:.3f} - {r['negative']:.3f} "
        f"A {r['absolute']:.3f} src {r['net_source_region']:.5f} | |d| {r['diff_absolute']:.4f} "
        f"out {r['diff_absolute_outside']:.4f} rest {r['restored_max_diff_over_sigma']:.2e} s "
        f"n {r['components']} cyc {r['major_cycles']} loops {r['sub_minor_loops']}"
    )
out.write_text(json.dumps(rec, indent=1) + "\n")
