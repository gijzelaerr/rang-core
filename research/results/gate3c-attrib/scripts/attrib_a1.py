"""A1 of research/gate3c-attrib.md (post hoc): section 8's Tier 0 extended
with per-source dumps, LS-shared, LS-fixed and RES in differential form.

    python attrib_a1.py IN_DIR OUT.json
"""

import json
import math
import sys
import time
from pathlib import Path

import numpy as np
from scipy.stats import spearmanr

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from attrib import (
    ARMS,
    NCH,
    STEM,
    lin_amp,
    mad,
    psf_conv,
    radius_mask,
    restored_box,
    stats,
)
from e1b_score import _open, fit_cut, fit_psf_beam
from e2_score3c_a import flux_at

VARIANTS = ("base", "LS", "LS_shared", "LS_fixed", "FIT", "RES")


def free_fit(cut, cx, cy, beam, x, y):
    return float(fit_cut(cut, cx, cy, beam, float(cut[4, 4]), float(x), float(y))[0])


def main(in_dir, out_path):
    t0 = time.time()
    d = Path(in_dir)
    sc1 = json.loads((d / "g3c-w1.json").read_text("utf-8"))
    sc2 = json.loads((d / "g3c-w2.json").read_text("utf-8"))
    inner = {
        i: {
            (s["x"], s["y"]): s
            for s in sc["compact"]["sources"]
            if s.get("in_0p7deg") and s.get("ratio") is not None
        }
        for i, sc in ((1, sc1), (2, sc2))
    }
    set1, set2 = sorted(inner[1]), sorted(inner[2])
    matched = sorted(set(set1) & set(set2))
    keys = sorted(set(set1) | set(set2))
    sigma = float(sc1["compact"]["sigma_jy"])
    bmaj = float(sc1["compact"]["beam_major_pix"])
    snr = [inner[1][k]["snr"] for k in matched]
    h = math.ceil(8 * bmaj) + 1
    yy, xx = np.mgrid[-h : h + 1, -h : h + 1]
    rr = np.hypot(xx, yy)
    ann = (rr >= 3 * bmaj) & (rr <= 8 * bmaj)

    per = {v: {a: {k: [0.0] * NCH for k in keys} for a in ARMS} for v in VARIANTS}
    bgs = {a: {k: [0.0] * NCH for k in keys} for a in ARMS}
    idiff = {"gw": {k: [0.0] * NCH for k in keys}, "ww": {k: [0.0] * NCH for k in keys}}
    irms = {"gw": [], "ww": []}
    inner_mask = None
    for c in range(NCH):
        cc = f"{c:04d}"
        data, imaps = {}, {}
        for a in ARMS:
            stem = d / STEM[a].format(c=cc)
            model = _open(Path(f"{stem}-model.fits"))[0]
            resid = _open(Path(f"{stem}-residual.fits"))[0]
            dirty, hdr, _ = _open(Path(f"{stem}-dirty.fits"))
            psf = _open(Path(f"{stem}-psf.fits"))[0]
            beam = fit_psf_beam(psf)
            if inner_mask is None:
                inner_mask = radius_mask(hdr, model.shape)
            conv = psf_conv(model, psf)
            del psf
            imaps[a] = dirty - resid - conv
            data[a] = (model, resid, dirty - conv, beam)
            del conv, dirty
        igw = imaps["G"] - (imaps["W1"] + imaps["W2"]) / 2
        iww = imaps["W1"] - imaps["W2"]
        del imaps
        irms["gw"].append(float(np.sqrt(np.mean(igw[inner_mask] ** 2)) / sigma))
        irms["ww"].append(float(np.sqrt(np.mean(iww[inner_mask] ** 2)) / sigma))
        for x, y in keys:
            cy, cx = np.mgrid[y - 4 : y + 5, x - 4 : x + 5]
            cuts, bs = {}, {}
            for a in ARMS:
                model, resid, rstar, beam = data[a]
                box = restored_box(model, resid, x, y, beam, h)
                cuts[a] = box[h - 4 : h + 5, h - 4 : h + 5]
                bs[a] = float(np.median(box[ann]))
                bgs[a][(x, y)][c] = bs[a]
            bbar = sum(bs.values()) / 3
            for a in ARMS:
                model, resid, rstar, beam = data[a]
                ch = {"model": model, "resid": resid, "beam": beam}
                cut = cuts[a]
                per["base"][a][(x, y)][c] = flux_at(ch, float(x), float(y))
                per["RES"][a][(x, y)][c] = flux_at(
                    {"model": model, "resid": rstar, "beam": beam}, float(x), float(y)
                )
                per["LS"][a][(x, y)][c] = free_fit(cut - bs[a], cx, cy, beam, x, y)
                per["LS_shared"][a][(x, y)][c] = free_fit(
                    cut - bbar, cx, cy, beam, x, y
                )
                per["LS_fixed"][a][(x, y)][c] = lin_amp(
                    cut - bs[a], cx, cy, beam, float(x), float(y)
                )
                per["FIT"][a][(x, y)][c] = lin_amp(
                    cut, cx, cy, beam, float(x), float(y)
                )
            beam = data["W1"][3]
            for tag, im in (("gw", igw), ("ww", iww)):
                idiff[tag][(x, y)][c] = lin_amp(
                    im[y - 4 : y + 5, x - 4 : x + 5], cx, cy, beam, float(x), float(y)
                )
        del data, igw, iww
        print(f"channel {c} done, {time.time() - t0:.0f} s", flush=True)

    fl = {
        v: {a: {k: float(np.sum(per[v][a][k])) for k in keys} for a in ARMS}
        for v in VARIANTS
    }
    res = {
        "post_hoc": "A1",
        "variants": {v: stats(fl[v], set1, set2, matched, snr) for v in VARIANTS},
    }

    def dgw(v):
        f = fl[v]
        return np.array(
            [(f["G"][k] - (f["W1"][k] + f["W2"][k]) / 2) / NCH / sigma for k in matched]
        )

    def dww(v):
        f = fl[v]
        return np.array([(f["W1"][k] - f["W2"][k]) / NCH / sigma for k in matched])

    base_gw = dgw("base")
    chg = dgw("LS") - base_gw
    res["d_spreads"] = {v: {"gw": mad(dgw(v)), "ww": mad(dww(v))} for v in VARIANTS}
    res["ls_change"] = {
        "spread_change_gw": mad(chg),
        "spearman_change_vs_d_gw": float(spearmanr(chg, base_gw).statistic),
        "pearson_change_vs_d_gw": float(np.corrcoef(chg, base_gw)[0, 1]),
    }
    ig = np.array([np.sum(idiff["gw"][k]) / NCH / sigma for k in matched])
    iw = np.array([np.sum(idiff["ww"][k]) / NCH / sigma for k in matched])
    res["res_differential"] = {
        "inner_rms_gw_over_sigma": irms["gw"],
        "inner_rms_ww_over_sigma": irms["ww"],
        "source_fit_spread_gw": mad(ig),
        "source_fit_spread_ww": mad(iw),
    }
    res["per_source"] = [
        {
            "x": k[0],
            "y": k[1],
            "in_set1": k in inner[1],
            "in_set2": k in inner[2],
            "snr": (inner[1].get(k) or inner[2].get(k))["snr"],
            "flux": {v: {a: per[v][a][k] for a in ARMS} for v in VARIANTS},
            "bg": {a: bgs[a][k] for a in ARMS},
            "I_fit": {"gw": idiff["gw"][k], "ww": idiff["ww"][k]},
        }
        for k in keys
    ]
    res["sigma_jy"], res["seconds"] = sigma, time.time() - t0
    Path(out_path).write_text(json.dumps(res) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                v: {k: res["variants"][v][k] for k in ("s_GW", "s_WW", "excess")}
                for v in VARIANTS
            }
        )
    )
    print(
        json.dumps({k: res[k] for k in ("d_spreads", "ls_change", "res_differential")})
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
