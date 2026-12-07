# SPDX-License-Identifier: MIT
"""Terms 1 to 8 of research/wide-mask.md for arms M1 to M4 against M0, with
the definitions of compare_runs.py (the warm-start test).

wide_score.py M0_DIR NAME=DIR[=MASK] ...; each directory holds
image-MFS-{image,residual,model}.fits and image-report.json. Prints JSON."""

import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits
from scipy import ndimage


def load(p):
    return np.asarray(fits.getdata(p), np.float64).squeeze()


def compact_peaks(img, sigma, count=20):
    top = (img == ndimage.maximum_filter(img, 15)) & (img > 50 * sigma)
    ys, xs = np.nonzero(top)
    keep = []
    for yy, xx in sorted(zip(ys, xs, strict=True), key=lambda p: -img[p]):
        if min(yy, xx) < 8 or max(yy, xx) > img.shape[0] - 9:
            continue
        small = img[yy - 2 : yy + 3, xx - 2 : xx + 3].sum()
        wide = img[yy - 7 : yy + 8, xx - 7 : xx + 8].sum()
        if wide > 0 and small / wide > 0.5:
            keep.append((int(yy), int(xx)))
        if len(keep) == count:
            break
    return keep


def terms(d, off=None, mask=None):
    d = Path(d)
    img, res, mod = (
        load(d / f"image-MFS-{k}.fits") for k in ("image", "residual", "model")
    )
    n = img.shape[0]
    cell = abs(fits.getheader(d / "image-MFS-image.fits")["CDELT2"]) * 60
    y, x = np.indices(img.shape)
    rr = np.hypot(y - n // 2, x - n // 2) * cell
    ring = res[(rr >= 12) & (rr <= 25)]
    sigma = 1.4826 * np.median(abs(ring - np.median(ring)))
    if off is None:
        off = abs(img) <= 5 * sigma  # outside M0's 5 sigma pixels
    peaks = (
        (res == ndimage.maximum_filter(res, 5)) & (rr < 55) & (res > 5 * sigma) & off
    )
    report = json.loads((d / "image-report.json").read_text())
    run = report["run"]
    iy, ix = np.unravel_index(np.argmin(img), img.shape)
    far = rr > 10
    t = {
        "sigma_ujy": sigma * 1e6,
        "ring_rms_ujy": float(ring.std() * 1e6),
        "residual_rms_inside_10_ujy": float(res[rr < 10].std() * 1e6),
        "residual_peaks_5sigma": int(peaks.sum()),
        "model_jy": float(mod.sum()),
        "negative_model_jy": float(mod[mod < 0].sum()),
        "model_beyond_10_positive_jy": float(mod[far & (mod > 0)].sum()),
        "model_beyond_10_negative_jy": float(mod[far & (mod < 0)].sum()),
        "deepest_negative_ujy": float(img.min() * 1e6),
        "deepest_negative_r_arcmin": float(rr[iy, ix]),
        "peak_jy": float(img.max()),
        "components": run["components"],
        "major_cycles": run["major_cycles"],
        "stop": run["stop"],
        "gemclean_seconds": report["seconds"],
    }
    if mask is not None:
        m = load(mask) != 0
        t["abs_model_outside_mask_jy"] = float(abs(mod[~m]).sum())
    return img, sigma, off, t


def main():
    img0, sigma0, off, t0 = terms(sys.argv[1])
    spots = compact_peaks(img0, sigma0)
    out = {"M0": t0, "compact_count": len(spots)}
    for spec in sys.argv[2:]:
        name, d, *mask = spec.split("=")
        img, _, _, t = terms(d, off, mask[0] if mask else None)
        t["compact_max_rel"] = float(max(abs(img[p] / img0[p] - 1) for p in spots))
        r = {
            "1_ring_rms": t["ring_rms_ujy"] / t0["ring_rms_ujy"],
            "2_residual_rms_inside_10": t["residual_rms_inside_10_ujy"]
            / t0["residual_rms_inside_10_ujy"],
            "3_peaks_minus_m0": t["residual_peaks_5sigma"]
            - t0["residual_peaks_5sigma"],
            "4_compact_max_rel": t["compact_max_rel"],
            "5_negative_model": t["negative_model_jy"] / t0["negative_model_jy"],
            "6_deepest_negative": t["deepest_negative_ujy"]
            / t0["deepest_negative_ujy"],
        }
        t["ratio"] = r
        p = {
            "1": r["1_ring_rms"] <= 1.02,
            "2": r["2_residual_rms_inside_10"] <= 1.05,
            "3": r["3_peaks_minus_m0"] <= 20,
            "4": r["4_compact_max_rel"] <= 0.01,
            "5": r["5_negative_model"] <= 0.5,
            "6": r["6_deepest_negative"] <= 0.75,
        }
        t["pass"] = p
        t["verdict"] = (
            "better"
            if all(p.values())
            else "worse"
            if not (p["1"] and p["2"] and p["4"])
            else "no difference that matters"
        )
        out[name] = t
    print(json.dumps(out, indent=1))


main()
