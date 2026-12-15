#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Issue #377 (research/tclean-xcheck-377.md section 3): gates T1-T5 on the
arms run377.sh wrote into OUT.

T1/T4: a direct DFT of field 3's DATA at 64 pixels: Stokes I and its
weights as rang forms them (`core_weights.stokes_i`, WSClean's -pol I),
times the imaging weights (`core_weights.imaging_weights`: 1 for natural,
WSClean's Briggs on the padded 1.2 grid for briggs 0); dirty = sum W V
exp(-2 pi i (u l + v m + w (n - 1))) / sum W, l = CDELT1 (x - CRPIX1).
The DFT checks gridding and FFT exactly; the weights are rang's, and
T2/T3 compare them with tclean's.

    python score377.py MS OUT  -> OUT/score.json and stdout
"""

import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits
from rang import core_ms, core_weights

PIXELS = 55
T1_LIMIT = 1e-4
T2_INNER, T2_WHOLE, T3_WHOLE = 2e-3, 1e-2, 5e-4


def load(path):
    with fits.open(path) as h:
        return np.squeeze(h[0].data).astype(float), h[0].header


def ms_arrays(ms):
    t = core_ms.open_table(str(ms))
    g = lambda c: np.asarray(t.getcol(c))
    sel = (g("FIELD_ID") == 3) & (g("ANTENNA1") != g("ANTENNA2")) & ~g("FLAG_ROW")
    uvw, data, flag = g("UVW")[sel], g("DATA")[sel], g("FLAG")[sel]
    if "WEIGHT_SPECTRUM" in t.colnames():
        w = g("WEIGHT_SPECTRUM")[sel]
    else:
        w = np.repeat(g("WEIGHT")[sel][:, None, :], data.shape[1], 1)
    sw = core_ms.open_table(str(Path(ms) / "SPECTRAL_WINDOW"))
    nu = np.asarray(sw.getcol("CHAN_FREQ"))[0]
    return uvw, data, w, flag, nu


def dft_points(ms, mode, header, points):
    uvw, data, w, flag, nu = ms_arrays(ms)
    vis, wt = core_weights.stokes_i(data, w, flag)
    lam = core_weights.wsclean_wavelengths(nu)
    if mode == "briggs":
        n = core_weights.padded_size(512)
        iw = core_weights.imaging_weights(
            uvw, lam, wt, np.ones(len(uvw), bool), mode="briggs", robust=0.0,
            width=n, height=n, pixel_scale=core_weights.pixel_scale_radians(2.0),
            return_grid=False,
        )["weights"]  # fmt: skip
    else:
        iw = np.ones_like(wt)
    big = wt.astype(float) * iw
    u, v, ww = (uvw[:, k : k + 1] / lam for k in range(3))
    cd1, cd2 = np.radians(header["CDELT1"]), np.radians(header["CDELT2"])
    out = []
    for y, x in points:
        lx = cd1 * (x + 1 - header["CRPIX1"])
        my = cd2 * (y + 1 - header["CRPIX2"])
        nn = np.sqrt(1 - lx * lx - my * my)
        ph = np.exp(-2j * np.pi * (u * lx + v * my + ww * (nn - 1)))
        out.append(float(np.real((big * vis * ph).sum()) / big.sum()))
    return np.array(out)


def diff(g, t):
    pk = float(np.nanmax(np.abs(t)))
    d = np.abs(g - t) / pk
    return {"tclean_peak": pk, "gem_peak": float(np.nanmax(np.abs(g))),
            "whole": float(np.nanmax(d)), "inner": float(d[128:384, 128:384].max()),
            "rms": float(np.sqrt(np.nanmean(d**2)))}  # fmt: skip


def main(ms, out):
    out = Path(out)
    res = {"T1": {}, "T2": {}, "T3": {}, "T4": {}, "T5": {}}
    for wt in ("natural", "briggs"):
        gw, h = load(out / f"g-{wt}-w-dirty.fits")
        py, px = np.unravel_index(np.argmax(np.abs(gw)), gw.shape)
        pts = [(py + a, px + b) for a in (-1, 0, 1) for b in (-1, 0, 1)]
        rng = np.random.default_rng(377)
        pts += [tuple(int(c) for c in p) for p in rng.integers(0, 512, (PIXELS, 2))]
        dft = dft_points(ms, wt, h, pts)
        ys, xs = np.array(pts).T
        pk = float(np.abs(dft).max())
        tw, _ = load(out / f"t-{wt}-wproject.image.fits")
        e_g = np.abs(gw[ys, xs] - dft) / pk
        res["T1"][wt] = {"dft_peak": pk, "max": float(e_g.max()),
                         "pass": bool(e_g.max() <= T1_LIMIT)}  # fmt: skip
        res["T4"][wt] = {"gem_w_max": float(e_g.max()),
                         "tclean_wproject_max": float((np.abs(tw[ys, xs] - dft) / pk).max()),
                         "at_peak": {"dft": float(dft[4]), "gem": float(gw[py, px]),
                                     "tclean_wproject": float(tw[py, px])}}  # fmt: skip
        g0, _ = load(out / f"g-{wt}-now-dirty.fits")
        t0, ht = load(out / f"t-{wt}-standard.image.fits")
        d = diff(g0, t0)
        d["pass"] = d["inner"] <= T2_INNER and d["whole"] <= T2_WHOLE
        res["T2"][wt] = d
        gp, _ = load(out / f"g-{wt}-now-psf.fits")
        tp, _ = load(out / f"t-{wt}-standard.psf.fits")
        d = diff(gp, tp)
        c_g = np.unravel_index(np.argmax(gp), gp.shape)
        c_t = np.unravel_index(np.argmax(tp), tp.shape)
        d["peak_at"] = [list(map(int, c_g)), list(map(int, c_t))]
        d["pass"] = d["whole"] <= T3_WHOLE and c_g == c_t == (256, 256)
        res["T3"][wt] = d
        res["T5"][wt] = {k: [h.get(k), ht.get(k)] for k in
                         ("CRVAL1", "CRVAL2", "CDELT1", "CDELT2", "CRPIX1", "CRPIX2",
                          "BUNIT", "CRVAL3")}  # fmt: skip
    res["pass"] = all(v["pass"] for k in ("T1", "T2", "T3") for v in res[k].values())
    text = json.dumps(res, indent=1, default=str)
    (out / "score.json").write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        raise SystemExit(2)
    raise SystemExit(main(*sys.argv[1:]))
