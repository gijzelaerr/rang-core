# SPDX-License-Identifier: MIT
"""diag_measure.py: post hoc diagnostic measures for research/v5-obit.md section 12.

    diag_measure.py RUN_DIR SOURCES_JSON NOISE_MASK.fits > diag.json

Reads the same images as the frozen ../v5-obit-scripts/v5_measure.py (which stays unchanged and
is also run on every restored image), and adds measures that do not depend on the imager's
restoring beam:

- per plane: noise (1.4826 MAD, std) in the frozen pilot noise mask, header beam;
- per source and plane: the peak (largest pixel within 2 px of the frozen position), which for
  an unresolved source is its flux density in a restored image (any restoring beam) and in a
  dirty image (peak-normalised dirty beam); a fixed 30 arcsec aperture sum over the image's
  own beam area (reported only);
- per source: alpha from the sub-band peaks (log-log least squares, positive peaks only);
- the sub-band images combined two ways, with the noise of each: weights 1/sigma^2 (what
  MFImage's per-pixel fit returns in plane 1 wherever a pixel spectrum has a negative value)
  and the plain mean.

WSClean runs: w-000k-image.fits (else -dirty.fits) and w-MFS-image.fits (else -dirty);
MFImage runs: the one *I.fits cube (plane 1 fit, plane 2 alpha, then the sub-bands).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits
from astropy.wcs import WCS

NU0 = 1.043e9
R_FIX = 30.0  # arcsec


def beam(h):
    if "BMAJ" in h:
        return h["BMAJ"] * 3600, h["BMIN"] * 3600, h.get("BPA", 0.0)
    if "CLEANBMJ" in h:
        return h["CLEANBMJ"] * 3600, h["CLEANBMN"] * 3600, h.get("CLEANBPA", 0.0)
    return float("nan"), float("nan"), float("nan")


def planes(run: Path):
    out = []
    for kind in ("image", "dirty"):
        if (run / f"w-MFS-{kind}.fits").exists():
            for k in range(64):
                f = run / f"w-{k:04d}-{kind}.fits"
                if not f.exists():
                    break
                h = fits.open(f)[0]
                out.append(
                    (
                        str(k),
                        h.data[0, 0].astype(np.float64),
                        h.header,
                        float(h.header["CRVAL3"]),
                    )
                )
            h = fits.open(run / f"w-MFS-{kind}.fits")[0]
            out.append(
                (
                    "MFS",
                    h.data[0, 0].astype(np.float64),
                    h.header,
                    float(h.header["CRVAL3"]),
                )
            )
            return out, kind
    cubes = [f for f in run.glob("*.fits") if f.name.upper().endswith("I.FITS")]
    if len(cubes) != 1:
        raise SystemExit(f"no image in {run}: {cubes}")
    h = fits.open(cubes[0])[0]
    data = h.data.astype(np.float64)
    while data.ndim > 3:
        data = data[0]
    for k in range(data.shape[0] - 2):
        out.append(
            (
                str(k),
                data[2 + k],
                h.header,
                float(h.header.get(f"FREQ{k + 1:04d}", np.nan)),
            )
        )
    out.append(("MFS", data[0], h.header, float(h.header["CRVAL3"])))
    return out, "obit"


def noise_sel(img, w, mask, mw):
    ny, nx = img.shape
    yy, xx = np.mgrid[0:ny, 0:nx]
    ra, dec = w.all_pix2world(xx.ravel(), yy.ravel(), 0)
    mx, my = mw.all_world2pix(ra, dec, 0)
    mx = np.rint(mx).astype(int)
    my = np.rint(my).astype(int)
    ok = (mx >= 0) & (my >= 0) & (mx < mask.shape[1]) & (my < mask.shape[0])
    sel = np.zeros(ok.shape, bool)
    sel[ok] = mask[my[ok], mx[ok]] > 0
    return sel.reshape(img.shape)


def stats(v):
    v = v[np.isfinite(v)]
    return {
        "mad_jy": float(1.4826 * np.median(np.abs(v - np.median(v)))),
        "std_jy": float(np.std(v)),
    }


def at_source(img, w, h, ra, dec):
    cell = abs(h["CDELT2"]) * 3600
    x, y = w.all_world2pix([[ra, dec]], 0)[0]
    xi, yi = round(x), round(y)
    peak = float(np.nanmax(img[yi - 2 : yi + 3, xi - 2 : xi + 3]))
    bmaj, bmin, _ = beam(h)
    area = np.pi * bmaj * bmin / (4 * np.log(2)) / cell**2
    r = R_FIX / cell
    y0, y1, x0, x1 = int(y - r) - 1, int(y + r) + 2, int(x - r) - 1, int(x + r) + 2
    yy, xx = np.mgrid[y0:y1, x0:x1]
    ap = (yy - y) ** 2 + (xx - x) ** 2 <= r**2
    return peak, float(np.nansum(img[y0:y1, x0:x1][ap]) / area) if np.isfinite(
        area
    ) else float("nan")


def alpha(nu, s):
    s = np.asarray(s)
    ok = s > 0
    if ok.sum() < 2:
        return float("nan"), float("nan")
    a, b = np.polyfit(np.log(np.asarray(nu)[ok] / NU0), np.log(s[ok]), 1)
    return float(a), float(np.exp(b))


def main() -> None:
    run, srcf, maskf = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    srcs = json.loads(srcf.read_text())["pilot-512"]["sources"]
    mh = fits.open(maskf)[0]
    pl, kind = planes(run)
    w0 = WCS(pl[0][2]).celestial
    sel = noise_sel(pl[0][1], w0, mh.data, WCS(mh.header).celestial)
    rec = {"run": run.name, "kind": kind, "planes": [], "sources": [], "combined": {}}
    for label, img, h, freq in pl:
        b = beam(h)
        rec["planes"].append({"label": label, "freq_hz": freq, "bmaj_arcsec": b[0], "bmin_arcsec": b[1],
                              "bpa_deg": b[2], "noise": stats(img[sel])})  # fmt: skip
    subs = [p for p in pl if p[0] != "MFS"]
    mfs = next(p for p in pl if p[0] == "MFS")
    nu = [p[3] for p in subs]
    for s in srcs:
        pk, ap = zip(
            *[
                at_source(img, WCS(h).celestial, h, s["ra_deg"], s["dec_deg"])
                for _, img, h, _ in subs
            ]
        )
        a_pk, s0_pk = alpha(nu, pk)
        mpk, map_ = at_source(
            mfs[1], WCS(mfs[2]).celestial, mfs[2], s["ra_deg"], s["dec_deg"]
        )
        rec["sources"].append({"ra_deg": s["ra_deg"], "dec_deg": s["dec_deg"], "subband_peak_jy": list(pk),
                               "subband_ap30_jy": list(ap), "alpha_peak": a_pk, "s_nu0_peak_jy": s0_pk,
                               "mfs_peak_jy": mpk, "mfs_ap30_jy": map_})  # fmt: skip
    sig = np.array([p["noise"]["mad_jy"] for p in rec["planes"] if p["label"] != "MFS"])
    cube = np.stack([p[1] for p in subs])
    wts = 1.0 / sig**2
    iv = np.tensordot(wts / wts.sum(), cube, axes=1)
    mean = cube.mean(axis=0)
    rec["combined"] = {"invvar_noise": stats(iv[sel]), "mean_noise": stats(mean[sel]),
                       "invvar_predicted_mad_jy": float(1 / np.sqrt(wts.sum()))}  # fmt: skip
    print(json.dumps(rec, indent=1))


if __name__ == "__main__":
    main()
