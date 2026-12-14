# SPDX-License-Identifier: MIT
"""Compare the images of two dev_bench image runs (research/beam-band-131.md, section 4).

    python compare.py OFF_DIR ON_DIR OUT.json

Dirty images and PSFs: byte-identical. Restored images: max |on - off| over
sigma on and off source (sigma = 1.4826 MAD of the off arm's residual image;
on source = |off restored| > 5 sigma). Model images: relative difference of
the sums. Tolerances: 1 sigma, 0.1 sigma, 1e-3.
"""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits

TOL_ON, TOL_OFF, TOL_MODEL = 1.0, 0.1, 1e-3


def find(root):
    return {p.name: p for p in sorted(Path(root).rglob("*.fits"))}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def data(path):
    return np.squeeze(fits.getdata(path)).astype(np.float64)


def main(off_dir, on_dir, out):
    off, on = find(off_dir), find(on_dir)
    result = {"off": str(off_dir), "on": str(on_dir), "only_in_one": sorted(set(off) ^ set(on))}
    identical, images, models = {}, {}, {}
    for name in sorted(set(off) & set(on)):
        same = sha(off[name]) == sha(on[name])
        if name.endswith(("-dirty.fits", "-psf.fits")):
            identical[name] = same
        elif name.endswith("-image.fits"):
            a, b = data(off[name]), data(on[name])
            res = data(off[name.replace("-image.fits", "-residual.fits")])
            fin = np.isfinite(res)
            sigma = 1.4826 * np.median(np.abs(res[fin] - np.median(res[fin])))
            d = np.abs(b - a)
            src = np.abs(a) > 5 * sigma
            rec = {
                "sigma": float(sigma),
                "source_pixels": int(src.sum()),
                "max_on_sigma": float(np.nanmax(d[src]) / sigma) if src.any() else 0.0,
                "max_off_sigma": float(np.nanmax(d[~src]) / sigma),
                "byte_identical": same,
            }
            rec["pass"] = rec["max_on_sigma"] <= TOL_ON and rec["max_off_sigma"] <= TOL_OFF
            images[name] = rec
        elif name.endswith("-model.fits"):
            sa, sb = float(np.nansum(data(off[name]))), float(np.nansum(data(on[name])))
            rel = abs(sb - sa) / abs(sa) if sa else abs(sb - sa)
            models[name] = {
                "sum_off": sa,
                "sum_on": sb,
                "rel": rel,
                "byte_identical": same,
                "pass": rel <= TOL_MODEL,
            }
    result.update(identical=identical, images=images, models=models)
    result["worst"] = {
        "max_on_sigma": max((r["max_on_sigma"] for r in images.values()), default=None),
        "max_off_sigma": max((r["max_off_sigma"] for r in images.values()), default=None),
        "model_rel": max((r["rel"] for r in models.values()), default=None),
    }
    result["pass"] = bool(
        identical
        and images
        and models
        and not result["only_in_one"]
        and all(identical.values())
        and all(r["pass"] for r in images.values())
        and all(r["pass"] for r in models.values())
    )
    Path(out).write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps({"pass": result["pass"], **result["worst"]}))


if __name__ == "__main__":
    main(*sys.argv[1:4])
