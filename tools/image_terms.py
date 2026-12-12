# SPDX-License-Identifier: MIT
"""Terms of one image against a base image, on real data (no truth).

The terms and thresholds of research/wide-mask.md section 2 (frozen
2026-12-06; first written as research/results/wide-mask/score.py), used by
`tools/batch_run.py` (research/batch-run.md section 3) and by the image cut
fixtures:

1. ring rms of the residual (12-25 arcmin from the centre);
2. residual rms inside 10 arcmin;
3. residual peaks above 5 sigma within 55 arcmin, outside the base's 5 sigma
   pixels;
4. the 20 brightest compact sources of the base: the arm's pixel against the
   base's, largest relative difference;
5. negative model flux;
6. the deepest restored negative.

    python tools/image_terms.py BASE_PREFIX NAME=PREFIX[=MASK] ...

A prefix is a path without `-MFS-image.fits` (or `-image.fits` for a single
channel). Prints JSON: the base's numbers, and per arm its numbers, the
ratios, wide-mask's reading (`better`, `worse`, `no difference that matters`)
and the batch run's (`worse`, `changed`, `not worse`). `--radii RING_IN
RING_OUT INNER FIELD` (arcmin) replaces 12 25 10 55 for a small image.

Needs numpy and astropy.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

RADII = (12.0, 25.0, 10.0, 55.0)
# wide-mask.md section 2
LIMITS = {
    "1_ring_rms": 1.02,
    "2_residual_rms_inner": 1.05,
    "3_peaks_minus_base": 20,
    "4_compact_max_rel": 0.01,
    "5_negative_model": 0.5,
    "6_deepest_negative": 0.75,
}
COMPACT = 20


def max_filter(a, size):
    """Maximum over a size x size window centred on each pixel (edges use the
    part of the window inside the image)."""
    from numpy.lib.stride_tricks import sliding_window_view

    half = size // 2
    out = a
    for axis in (0, 1):
        pad = [(0, 0), (0, 0)]
        pad[axis] = (half, half)
        padded = np.pad(out, pad, constant_values=-np.inf)
        out = sliding_window_view(padded, size, axis=axis).max(axis=-1)
    return out


def products(prefix):
    """(image, residual, model) paths of a prefix; the model may be absent."""
    prefix = str(prefix)
    for middle in ("-MFS", ""):
        image = Path(f"{prefix}{middle}-image.fits")
        if image.exists():
            model = Path(f"{prefix}{middle}-model.fits")
            return (
                image,
                Path(f"{prefix}{middle}-residual.fits"),
                model if model.exists() else None,
            )
    raise FileNotFoundError(f"no image for prefix {prefix}")


def load(path):
    from astropy.io import fits

    return np.asarray(fits.getdata(path), np.float64).squeeze()


def radius_arcmin(path, shape):
    from astropy.io import fits

    cell = abs(fits.getheader(path)["CDELT2"]) * 60
    y, x = np.indices(shape)
    return np.hypot(y - shape[0] // 2, x - shape[1] // 2) * cell


def compact_peaks(img, sigma, count=COMPACT):
    """Pixels (y, x) of the brightest compact sources: local maxima above
    50 sigma holding more than half of their 15 x 15 flux in the central
    5 x 5."""
    top = (img == max_filter(img, 15)) & (img > 50 * sigma)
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


def measure(prefix, radii=RADII, spots=None, off=None, mask=None):
    """The numbers of one image. `spots`: pixels whose values are recorded
    (default: its own compact peaks). `off`: pixels counted for term 3
    (default: its own pixels within 5 sigma). Returns (record, off)."""
    ring_in, ring_out, inner, field = radii
    image, residual, model = products(prefix)
    img, res = load(image), load(residual)
    rr = radius_arcmin(image, img.shape)
    ring = res[(rr >= ring_in) & (rr <= ring_out)]
    sigma = float(1.4826 * np.median(abs(ring - np.median(ring))))
    if off is None:
        off = abs(img) <= 5 * sigma
    peaks = (res == max_filter(res, 5)) & (rr < field) & (res > 5 * sigma) & off
    if spots is None:
        spots = compact_peaks(img, sigma)
    iy, ix = np.unravel_index(np.argmin(img), img.shape)
    record = {
        "sigma_ujy": sigma * 1e6,
        "ring_rms_ujy": float(ring.std() * 1e6),
        "residual_rms_inner_ujy": float(res[rr < inner].std() * 1e6),
        "residual_peaks_5sigma": int(peaks.sum()),
        "deepest_negative_ujy": float(img.min() * 1e6),
        "deepest_negative_r_arcmin": float(rr[iy, ix]),
        "peak_jy": float(img.max()),
        "spots": [[int(y), int(x)] for y, x in spots],
        "spot_values_jy": [float(img[y, x]) for y, x in spots],
        "radii_arcmin": list(radii),
    }
    if model is not None:
        mod = load(model)
        far = rr > inner
        record.update(
            model_jy=float(mod.sum()),
            negative_model_jy=float(mod[mod < 0].sum()),
            model_outer_positive_jy=float(mod[far & (mod > 0)].sum()),
            model_outer_negative_jy=float(mod[far & (mod < 0)].sum()),
        )
        if mask is not None:
            inside = load(mask) != 0
            record["abs_model_outside_mask_jy"] = float(abs(mod[~inside]).sum())
    return record, off


def _ratio(new, old):
    return float(new / old) if old else (1.0 if not new else float("inf"))


def compare(arm, base):
    """Ratios, the terms that hold, and both readings of an arm's record
    against the base's. The arm's `spot_values_jy` must be at the base's
    `spots`."""
    if arm["spots"] != base["spots"]:
        raise ValueError("the arm's spots are not the base's")
    rel = [
        abs(a / b - 1)
        for a, b in zip(arm["spot_values_jy"], base["spot_values_jy"], strict=True)
    ]
    ratios = {
        "1_ring_rms": _ratio(arm["ring_rms_ujy"], base["ring_rms_ujy"]),
        "2_residual_rms_inner": _ratio(
            arm["residual_rms_inner_ujy"], base["residual_rms_inner_ujy"]
        ),
        "3_peaks_minus_base": arm["residual_peaks_5sigma"]
        - base["residual_peaks_5sigma"],
        "4_compact_max_rel": float(max(rel, default=0.0)),
        "6_deepest_negative": _ratio(
            arm["deepest_negative_ujy"], base["deepest_negative_ujy"]
        ),
    }
    if "negative_model_jy" in arm and "negative_model_jy" in base:
        ratios["5_negative_model"] = _ratio(
            arm["negative_model_jy"], base["negative_model_jy"]
        )
    holds = {key[0]: bool(value <= LIMITS[key]) for key, value in ratios.items()}
    worse = not (holds["1"] and holds["2"])
    return {
        "ratios": ratios,
        "holds": holds,
        "compact_count": len(rel),
        # wide-mask.md section 2
        "wide_mask": (
            "better"
            if all(holds.values()) and "5" in holds
            else "worse"
            if worse or not holds["4"]
            else "no difference that matters"
        ),
        # batch-run.md section 3
        "batch": "worse" if worse else "not worse" if holds["4"] else "changed",
    }


def read(base_prefix, arm_prefix, radii=RADII, mask=None):
    """(base record, arm record, comparison) of two images on disk."""
    base, off = measure(base_prefix, radii)
    spots = [tuple(p) for p in base["spots"]]
    arm, _ = measure(arm_prefix, radii, spots=spots, off=off, mask=mask)
    return base, arm, compare(arm, base)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("base")
    parser.add_argument("arms", nargs="+", metavar="NAME=PREFIX[=MASK]")
    parser.add_argument("--radii", nargs=4, type=float, default=list(RADII))
    args = parser.parse_args(argv)
    radii = tuple(args.radii)
    base, off = measure(args.base, radii)
    spots = [tuple(p) for p in base["spots"]]
    out = {"base": base}
    for spec in args.arms:
        name, prefix, *mask = spec.split("=")
        arm, _ = measure(
            prefix, radii, spots=spots, off=off, mask=mask[0] if mask else None
        )
        out[name] = {**arm, **compare(arm, base)}
    json.dump(out, sys.stdout, indent=1)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
