# SPDX-License-Identifier: MIT
"""compare_runs.py RUN_A RUN_B FIELD: two selfcal runs of one configuration.

Prints the terms of research/selfcal-warm-start.md section 2 for B against A:
the final image (ring rms, peak / rms, deepest negative, peaks above 5 sigma
off source), the peak fluxes of the 20 brightest compact sources, the gain
differences of every round's table (unflagged solutions) and the image
difference off and on source. RUN_x is a run directory holding selfcal/FIELD.
"""

import json
import sys
from pathlib import Path

import numpy as np
import zarr
from astropy.io import fits
from scipy import ndimage


def load(path):
    return np.asarray(fits.getdata(path), np.float64).squeeze()


def gains(root):
    out = {}
    for table in sorted(root.glob("round-*/gains.qc")):
        for term in sorted(p for p in table.iterdir() if p.is_dir()):
            for chunk in sorted(p for p in term.iterdir() if p.is_dir()):
                g = zarr.open(str(chunk), mode="r")
                out[f"{table.parent.name}/{chunk.name}"] = (
                    np.asarray(g["gains"]),
                    np.asarray(g["gain_flags"]).astype(bool),
                )
    return out


def image_terms(d):
    img, res = load(d / "image-MFS-image.fits"), load(d / "image-MFS-residual.fits")
    n = res.shape[0]
    cell = abs(fits.getheader(d / "image-MFS-image.fits")["CDELT2"]) * 60
    y, x = np.ogrid[:n, :n]
    rr = np.hypot(x - n / 2, y - n / 2) * cell
    ring = res[(rr >= 12) & (rr <= 25)]
    sigma = 1.4826 * np.median(abs(ring - np.median(ring)))
    on = abs(img) > 5 * sigma
    peaks = (res == ndimage.maximum_filter(res, 5)) & (rr < 55) & (res > 5 * sigma)
    return img, rr, sigma, on, {
        "sigma_ujy": sigma * 1e6,
        "ring_rms_ujy": ring.std() * 1e6,
        "peak": img.max(),
        "dr": img.max() / ring.std(),
        "min_mjy": img.min() * 1e3,
        "residual_peaks_5sigma": int(peaks.sum()),
        "model_jy": load(d / "image-MFS-model.fits").sum(),
    }


def compact_peaks(img, sigma, count=20):
    """The brightest local maxima whose 5x5 box holds over half of a 15x15 box's flux."""
    top = (img == ndimage.maximum_filter(img, 15)) & (img > 50 * sigma)
    ys, xs = np.nonzero(top)
    keep = []
    for yy, xx in sorted(zip(ys, xs), key=lambda p: -img[p]):
        if min(yy, xx) < 8 or max(yy, xx) > img.shape[0] - 9:
            continue
        small = img[yy - 2 : yy + 3, xx - 2 : xx + 3].sum()
        wide = img[yy - 7 : yy + 8, xx - 7 : xx + 8].sum()
        if wide > 0 and small / wide > 0.5:
            keep.append((int(yy), int(xx)))
        if len(keep) == count:
            break
    return keep


def main():
    a, b, field = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
    fa, fb = (r / "selfcal" / field for r in (a, b))
    ia, rr, sigma, on, ta = image_terms(fa / "final")
    ib, _, _, _, tb = image_terms(fb / "final")
    out = {"a": ta, "b": tb}
    d = ib - ia
    out["difference_sigma"] = {
        "off": float(d[~on].std() / sigma),
        "on": float(np.sqrt((d[on] ** 2).mean()) / sigma),
        "max": float(abs(d).max() / sigma),
    }
    spots = compact_peaks(ia, sigma)
    rel = [float(ib[p] / ia[p] - 1) for p in spots]
    out["compact_peaks"] = {
        "count": len(spots),
        "faintest_jy": float(min(ia[p] for p in spots)) if spots else None,
        "max_rel": max(map(abs, rel), default=None),
        "median_abs_rel": float(np.median(np.abs(rel))) if rel else None,
    }
    ga, gb = gains(fa), gains(fb)
    out["gains"] = {}
    for key in sorted(set(ga) & set(gb)):
        (xa, wa), (xb, wb) = ga[key], gb[key]
        if xa.shape != xb.shape:
            out["gains"][key] = "shapes differ"
            continue
        ok = ~wa.reshape(xa.shape[:-1] + (-1,))[..., :1].repeat(xa.shape[-1], -1) if wa.shape != xa.shape else ~wa
        ok &= ~(wb if wb.shape == xb.shape else wb.reshape(ok.shape[:-1] + (-1,))[..., :1].repeat(xb.shape[-1], -1))
        ok &= (abs(xa) > 0) & (abs(xb) > 0)
        amp = (abs(xb[ok]) / abs(xa[ok]) - 1) * 100
        ph = np.degrees(np.angle(xb[ok] * np.conj(xa[ok])))
        out["gains"][key] = {
            "solutions": int(ok.sum()),
            "amp_rms_pct": float(np.sqrt((amp**2).mean())),
            "amp_max_pct": float(abs(amp).max()),
            "phase_rms_deg": float(np.sqrt((ph**2).mean())),
            "phase_max_deg": float(abs(ph).max()),
        }
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
