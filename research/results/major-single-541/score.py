# SPDX-License-Identifier: MIT
"""#541 cut scorer (research/major-single-541.md section 4): X1, X3, F1, F2
per run and mode (GeMClean against WSClean 3.7), E across modes, and the
Högbom-mask mechanism numbers. Usage: score.py OUT.json"""

import json
import re
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits

import os
GS = os.environ.get("GSFX", "")
RUNS = os.environ.get("RUNS", "JPM")
SKY = {"J": "H6", "P": "H6", "M": "H4"}


def img(path):
    return fits.getdata(path).squeeze().astype(np.float64)


def model_path(d, run):
    return d / ("img-MFS-model.fits" if run == "J" else "img-model.fits")


def resid_path(d, run):
    return d / ("img-MFS-residual.fits" if run == "J" else "img-residual.fits")


def wsc_stages(log):
    """(finishing major iteration, major iterations) from WSClean's log."""
    lines = log.read_text(errors="replace").splitlines()
    # Each major iteration logs one "Estimated standard deviation" line.
    sig = [i for i, l in enumerate(lines) if "Estimated standard deviation of background noise" in l]
    fin = [i for i, l in enumerate(lines) if "Auto-masking threshold reached" in l]
    finishing = sum(1 for i in sig if i < fin[0]) if fin else None
    sigmas = [
        float(re.search(r"noise: ([0-9.eE+-]+) ?(µJy|mJy|Jy|KJy)", lines[i]).group(1))
        * {"µJy": 1e-6, "mJy": 1e-3, "Jy": 1.0, "KJy": 1e3}[
            re.search(r"noise: [0-9.eE+-]+ ?(µJy|mJy|Jy|KJy)", lines[i]).group(1)
        ]
        for i in sig
    ]
    return finishing, len(sig), sigmas


def gem_stages(d):
    m = json.loads((d / "img-mask.json").read_text())["auto"][0]
    return int(m["finishing_iteration"]), len(m["cycles"]), [c["sigma"] for c in m["cycles"]]


def score_pair(run, mode, cat):
    g = Path(f"out/{run}-gem-{mode}{GS}")
    w = Path(f"out/{run}-wsc-{mode}")
    mg, mw = img(model_path(g, run)), img(model_path(w, run))
    rw = img(resid_path(w, run))
    n = rw.shape[0]
    a, b = n // 6, n - n // 6
    inner = rw[a:b, a:b]
    sigma = 1.4826 * float(np.median(np.abs(inner - np.median(inner))))
    h = fits.getheader(w / ("img-MFS-image.fits" if run == "J" else "img-image.fits"))
    pix = abs(h["CDELT1"])
    omega = np.pi * h["BMAJ"] * h["BMIN"] / (4 * np.log(2) * pix * pix)
    yy, xx = np.mgrid[0:n, 0:n]
    rows = []
    for c in cat:
        if c["kind"] != "point" or c["flux"] < 200 * sigma:
            continue
        ap = (xx - c["x"]) ** 2 + (yy - c["y"]) ** 2 <= 36
        npx = int(ap.sum())
        eps = 3 * sigma * np.sqrt(npx / omega)
        fg, fw = float(mg[ap].sum()), float(mw[ap].sum())
        bound = 0.02 * abs(fw) + np.sqrt(2) * eps
        rows.append({"x": c["x"], "y": c["y"], "S": c["flux"], "F_G": fg, "F_W": fw,
                     "bound": bound, "pass": abs(fg - fw) <= bound})
    gf, gn, gs = gem_stages(g)
    wf, wn, ws = wsc_stages(w / "log.txt")
    tg, tw = float(mg.sum()), float(mw.sum())
    k = min(gf or 0, wf or 0, len(gs), len(ws))
    x2 = [abs(gs[i] / ws[i] - 1) for i in range(k)]
    return {
        "sigma": sigma, "omega_px": omega,
        "X1": {"gem": gf, "wsc": wf, "pass": gf == wf},
        "X2_rel": x2,
        "X3": {"gem": gn, "wsc": wn, "pass": abs(gn - wn) <= 1},
        "F1": {"gem": tg, "wsc": tw, "rel": tg / tw - 1, "pass": abs(tg / tw - 1) <= 0.01},
        "F2": {"apertures": len(rows), "failed": [r for r in rows if not r["pass"]],
               "aperture_flux_gem": sum(r["F_G"] for r in rows),
               "aperture_flux_wsc": sum(r["F_W"] for r in rows),
               "pass": all(r["pass"] for r in rows)},
        "model_flux": {"gem": tg, "wsc": tw},
    }


def mechanism(run):
    """Högbom: support of each mode's model, and GeMClean's single-mode model
    flux outside the dual model's support (the dual mask is a subset of it)."""
    out = {}
    for who in ("gem", "wsc"):
        s = img(model_path(Path(f"out/{run}-{who}-single{GS if who == 'gem' else ''}"), run))
        d = img(model_path(Path(f"out/{run}-{who}-dual{GS if who == 'gem' else ''}"), run))
        out[who] = {
            "support_single_px": int((s != 0).sum()),
            "support_dual_px": int((d != 0).sum()),
            "single_flux_outside_dual_support": float(s[d == 0].sum()),
        }
    return out


def main():
    res = {}
    for run in RUNS:
        cat = json.loads(Path(f"{SKY[run]}.json").read_text())["components"]
        r = {mode: score_pair(run, mode, cat) for mode in ("single", "dual")}
        dw = r["single"]["model_flux"]["wsc"] - r["dual"]["model_flux"]["wsc"]
        dg = r["single"]["model_flux"]["gem"] - r["dual"]["model_flux"]["gem"]
        wd = r["dual"]["model_flux"]["wsc"]
        gated = abs(dw) >= 0.01 * abs(wd) and run in ("J", "P")
        r["E"] = {"dW": dw, "dG": dg, "dW_rel": dw / wd, "gated": gated,
                  "pass": (np.sign(dg) == np.sign(dw) and abs(dg - dw) <= 0.25 * abs(dw))
                  if gated else None}
        if run in ("J", "P"):
            r["mechanism"] = mechanism(run)
        res[run] = r
    Path(sys.argv[1]).write_text(json.dumps(res, indent=1, default=float) + "\n")
    for run, r in res.items():
        for mode in ("single", "dual"):
            p = r[mode]
            print(run, mode, "X1", p["X1"], "X3", p["X3"], "F1 %.4f" % p["F1"]["rel"],
                  p["F1"]["pass"], "F2", p["F2"]["apertures"], len(p["F2"]["failed"]))
        print(run, "E", r["E"])


if __name__ == "__main__":
    main()
