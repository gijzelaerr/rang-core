# SPDX-License-Identifier: MIT
"""beamfit.py: two beam estimators on any PSF (research/v5-obit.md section 12, post hoc).

    beamfit.py [--plane N] [--combine-rms P1 P2 ...] PSF.fits [PSF.fits ...]

For each PSF (one plane, default the first; --plane picks another of a cube):

- "main lobe": ../v5-obit-scripts/psf_halfpower.py, a Gaussian of peak 1 fitted to the connected
  pixels >= 35 % of the peak (V5 section 9's one estimator);
- "box": the method MFImage's beam fitter uses as read in Obit's ObitImageUtilFitBeam
  (ObitImageUtil.c 5750-5903, our own implementation): a Gaussian with its peak fixed at 1
  and its centre fixed on the peak pixel, fitted by least squares to every pixel of a
  51 x 51 pixel box (half-width 25) centred on the peak, sidelobes included.

--combine-rms forms, from a list of per-sub-band PSFs, their mean weighted by 1/rms of each
whole PSF plane (MFImage's combination rule, ObitImageMF.c 1236-1385, as read), and fits that.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits
from scipy import optimize

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "v5-obit-scripts"))
import psf_halfpower as hp

HW = 25


def load(path: str, plane: int = 0):
    h = fits.open(path)[0]
    img = h.data
    while img.ndim > 3:
        img = img[0]
    if img.ndim == 3:
        img = img[plane]
    return img.astype(np.float64), h.header


def gauss_fit(e, n, v):
    def model(p):
        sa, sb, th = p
        u = e * np.sin(th) + n * np.cos(th)
        w = e * np.cos(th) - n * np.sin(th)
        return np.exp(-0.5 * ((u / sa) ** 2 + (w / sb) ** 2)) - v

    r = optimize.least_squares(model, [5.0, 4.0, 0.0])
    sa, sb, th = r.x
    k = 2 * np.sqrt(2 * np.log(2))
    bmaj, bmin, pa = abs(sa) * k, abs(sb) * k, np.degrees(th)
    if bmin > bmaj:
        bmaj, bmin, pa = bmin, bmaj, pa + 90.0
    pa = (pa + 90.0) % 180.0 - 90.0
    return float(bmaj), float(bmin), float(pa), float(np.sqrt(np.mean(r.fun**2)))


def box(img, cell):
    py, px = np.unravel_index(np.nanargmax(img), img.shape)
    img = img / img[py, px]
    yy, xx = np.mgrid[py - HW : py + HW + 1, px - HW : px + HW + 1]
    v = img[yy, xx].ravel()
    e = (-(xx - px) * cell).ravel()
    n = ((yy - py) * cell).ravel()
    ok = np.isfinite(v)
    bmaj, bmin, pa, mis = gauss_fit(e[ok], n[ok], v[ok])
    return {"bmaj_arcsec": bmaj, "bmin_arcsec": bmin, "bpa_deg": pa, "rms_misfit": mis,
            "box_min": float(np.nanmin(v)), "psf_min": float(np.nanmin(img))}  # fmt: skip


def main_lobe(img, header):
    tmp = Path.cwd() / "_beamfit_tmp.fits"
    fits.PrimaryHDU(img, header).writeto(tmp, overwrite=True)
    try:
        return hp.fit(str(tmp))
    finally:
        tmp.unlink(missing_ok=True)


def rms(a):
    v = a[np.isfinite(a)]
    return float(np.sqrt(np.mean(v**2)))


def main() -> None:
    args = sys.argv[1:]
    plane = 0
    out = []
    if args[:1] == ["--plane"]:
        plane, args = int(args[1]), args[2:]
    if args[:1] == ["--combine-rms"]:
        imgs = [load(p) for p in args[1:]]
        ws = np.array([1.0 / rms(i) for i, _ in imgs])
        comb = sum(w * i for w, (i, _) in zip(ws, imgs)) / ws.sum()
        h = imgs[0][1]
        cell = abs(h["CDELT2"]) * 3600
        out.append({"file": "combined-1/rms", "inputs": args[1:], "weights": (ws / ws.sum()).tolist(),
                    "box": box(comb, cell), "main_lobe": main_lobe(comb, h)})  # fmt: skip
        args = []
    for p in args:
        img, h = load(p, plane)
        cell = abs(h["CDELT2"]) * 3600
        out.append(
            {
                "file": p,
                "plane": plane,
                "box": box(img, cell),
                "main_lobe": main_lobe(img, h),
            }
        )
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
