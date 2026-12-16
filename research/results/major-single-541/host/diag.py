# SPDX-License-Identifier: MIT
"""#541 host run: where single and dual differ, for GeMClean and WSClean 3.7.

    python diag.py PRE_GS PRE_GD PRE_WS PRE_WD PRE_K OUT.json

For each final image: MFS and per-channel model sums and the model support (nonzero
MFS model pixels). The single - dual model flux of each imager, split by the dual
run's support (inside: the same pixels cleaned deeper; outside: pixels dual never
cleaned) and, for GeMClean, by the dual run's saved Hogbom mask (img-masks.fits).
MFS dirty images of GeMClean against WSClean (same data, weights and column).
All sums within 0.95 deg of the centre, as imgdiff.py.
"""

import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits


def img(path):
    with fits.open(path) as h:
        return np.asarray(h[0].data, float).squeeze(), h[0].header


def rrms(v):
    return float(1.4826 * np.median(np.abs(v - np.median(v))))


def main(pgs, pgd, pws, pwd, pk, out):
    pre = {"Gs": pgs, "Gd": pgd, "Ws": pws, "Wd": pwd, "K": pk}
    m0, hd = img(f"{pk}-MFS-model.fits")
    ny, nx = m0.shape
    y, x = np.mgrid[:ny, :nx]
    r = np.hypot(x - hd["CRPIX1"] + 1, y - hd["CRPIX2"] + 1) * abs(hd["CDELT2"])
    inr = r <= 0.95
    res = {"images": {}}
    model = {}
    for k, p in pre.items():
        m, _ = img(f"{p}-MFS-model.fits")
        model[k] = m
        chans = []
        for c in range(3):
            f = Path(f"{p}-000{c}-model.fits")
            chans.append(float(img(f)[0][inr].sum()) if f.exists() else None)
        res["images"][k] = {
            "model_mfs_jy": float(m[inr].sum()),
            "model_chan_jy": chans,
            "support_px": int(np.count_nonzero(m[inr])),
            "negative_jy": float(m[inr & (m < 0)].sum()),
        }
    split = {}
    for imager, s, d in (("GeMClean", "Gs", "Gd"), ("WSClean", "Ws", "Wd")):
        sup = (model[d] != 0) & inr
        diff = model[s] - model[d]
        e = {
            "single_minus_dual_jy": float(diff[inr].sum()),
            "relative_to_dual": float(diff[inr].sum() / model[d][inr].sum()),
            "inside_dual_support_jy": float(diff[sup].sum()),
            "outside_dual_support_jy": float(diff[inr & ~sup].sum()),
            "single_support_outside_dual_px": int(np.count_nonzero((model[s] != 0) & inr & ~sup)),
            "dual_support_outside_single_px": int(np.count_nonzero(sup & (model[s] == 0))),
        }
        split[imager] = e
    for k in ("Gs", "Gd"):
        f = Path(f"{pre[k]}-masks.fits")
        if f.exists():
            mk, _ = img(f)
            mk = mk.reshape(-1, ny, nx)[0] != 0
            res["images"][k]["mask_px"] = int(np.count_nonzero(mk & inr))
            res["images"][k]["model_outside_own_mask_jy"] = float(model[k][inr & ~mk].sum())
    f = Path(f"{pgd}-masks.fits")
    if f.exists():
        mk = img(f)[0].reshape(-1, ny, nx)[0] != 0
        diff = model["Gs"] - model["Gd"]
        split["GeMClean"]["inside_dual_mask_jy"] = float(diff[inr & mk].sum())
        split["GeMClean"]["outside_dual_mask_jy"] = float(diff[inr & ~mk].sum())
    res["single_minus_dual"] = split
    dirty = {}
    for g, w in (("Gs", "Ws"), ("Gd", "Wd"), ("Gs", "Gd"), ("Ws", "Wd")):
        a, _ = img(f"{pre[g]}-MFS-dirty.fits")
        b, _ = img(f"{pre[w]}-MFS-dirty.fits")
        rb, _ = img(f"{pre[w]}-MFS-residual.fits")
        dirty[f"{g}-{w}"] = {
            "diff_rms_over_resid_rrms": float(np.sqrt(np.mean((a - b)[inr] ** 2)) / rrms(rb[inr])),
            "peak_ratio": float(a[inr].max() / b[inr].max()),
            "sum_ratio": float(a[inr].sum() / b[inr].sum()),
        }
    res["dirty"] = dirty
    Path(out).write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:])
