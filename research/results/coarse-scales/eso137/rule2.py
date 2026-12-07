# SPDX-License-Identifier: MIT
"""Rule 2 and rule 3 of research/coarse-scales.md on ESO 137-006.

rule2.py CONTROL_DIR NAME=DIR ... ; each directory holds image-MFS-{image,residual,model}.fits
and image-report.json, the control optionally image-masks.fits (-save-masks). Prints JSON.

Ring 12 to 25 arcmin of the residual; sigma = 1.4826 MAD of the control's ring (the sigma of
speed-research-2.md 4c: it reproduces 4c's largest difference, 34.8). On source, two
definitions, because 4c's own mask was not archived: "mask" = union over scales of the control's
saved automatic masks, "4sigma" = control's restored image above 4 sigma.
"""

import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits


def load(p):
    return np.asarray(fits.getdata(p), np.float64).squeeze()


def terms(d):
    d = Path(d)
    img, res, mod = (
        load(d / f"image-MFS-{k}.fits") for k in ("image", "residual", "model")
    )
    n = img.shape[0]
    cell = abs(fits.getheader(d / "image-MFS-image.fits")["CDELT2"]) * 60
    y, x = np.ogrid[:n, :n]
    rr = np.hypot(x - n / 2, y - n / 2) * cell
    ring = res[(rr >= 12) & (rr <= 25)]
    sigma = 1.4826 * np.median(abs(ring - np.median(ring)))
    rep = json.loads((d / "image-report.json").read_text())
    ms = rep["multiscale"][0]
    t = {
        "sigma_mad_ujy": sigma * 1e6,
        "ring_rms_ujy": float(ring.std() * 1e6),
        "peak_jy": float(img.max()),
        "peak_over_rms": float(img.max() / ring.std()),
        "deepest_negative_ujy": float(img.min() * 1e6),
        "model_jy": float(mod.sum()),
        "components": rep["run"]["components"],
        "major_cycles": rep["run"]["major_cycles"],
        "stop": rep["run"]["stop"],
        "end": ms["end"],
        "sub_minor_loops": ms["sub_minor_loops"],
        "wall_s": rep["seconds"]["wall"],
        "minor_s": sum(
            c["seconds"]["minor"] + c["seconds"]["resync"] for c in rep["run"]["cycles"]
        ),
        "lattice_rule": ms.get("lattice_rule"),
        "scales": [
            {
                "scale_pixels": s["scale_pixels"],
                "lattice_step": s.get("lattice_step"),
                "components": s["components"],
                "flux": s["flux"],
                "sub_minor_loops": s["sub_minor_loops"],
            }
            for s in ms["scales"]
        ],
    }
    return img, sigma, t


def main():
    c = Path(sys.argv[1])
    img0, sigma, t0 = terms(c)
    on = {"4sigma": img0 > 4 * sigma}
    if (c / "image-masks.fits").exists():
        on["mask"] = (np.asarray(fits.getdata(c / "image-masks.fits")) != 0).any(axis=0)
    out = {
        "control": t0,
        "on_source_fraction": {k: float(v.mean()) for k, v in on.items()},
    }
    for spec in sys.argv[2:]:
        name, d = spec.split("=")
        img, _, t = terms(d)
        diff = img - img0
        t["ring_rms_ratio"] = t["ring_rms_ujy"] / t0["ring_rms_ujy"]
        t["peak_over_rms_ratio"] = t["peak_over_rms"] / t0["peak_over_rms"]
        t["negative_deeper_sigma"] = (
            t0["deepest_negative_ujy"] - t["deepest_negative_ujy"]
        ) / (sigma * 1e6)
        t["model_rel"] = t["model_jy"] / t0["model_jy"] - 1
        t["max_abs_diff_sigma"] = float(abs(diff).max() / sigma)
        t["diff_rms_all_sigma"] = float(np.sqrt((diff**2).mean()) / sigma)
        t["diff"] = {
            k: {
                "off_sigma": float(np.sqrt((diff[~m] ** 2).mean()) / sigma),
                "on_sigma": float(np.sqrt((diff[m] ** 2).mean()) / sigma),
            }
            for k, m in on.items()
        }
        base = {
            "ring_rms": abs(t["ring_rms_ratio"] - 1) <= 0.02,
            "peak_over_rms": abs(t["peak_over_rms_ratio"] - 1) <= 0.02,
            "negative": t["negative_deeper_sigma"] <= 1.0,
            "max": t["max_abs_diff_sigma"] <= 1.5 * 34.8,
        }
        t["pass"] = {
            k: dict(
                base, off=v["off_sigma"] <= 1.5 * 0.109, on=v["on_sigma"] <= 1.5 * 1.03
            )
            for k, v in t["diff"].items()
        }
        t["rule2"] = {k: all(p.values()) for k, p in t["pass"].items()}
        t["loops_rise"] = [
            (s["sub_minor_loops"] / s0["sub_minor_loops"] - 1)
            if s0["sub_minor_loops"]
            else None
            for s, s0 in zip(t["scales"], t0["scales"], strict=True)
        ]
        out[name] = t
    print(json.dumps(out, indent=1, default=lambda o: o.item()))


main()
