# SPDX-License-Identifier: MIT
"""Scoring of research/gate3c-attrib.md section 11 (simulation S).

    python score.py RUN_ROOT A1_JSON OUT.json

RUN_ROOT holds truth/M-000c-model.fits, D/img-* (the twin's dirty and PSF)
and one directory per arm (G, W1, W2, G6, W6a, W6b) with img-000c-*.fits.
Sources: a1.json's per_source (E2-N's inner-0.7 deg candidates, union of the
two scores' sets) at their pixels less 1536. Arm flux: e2_score3c_a.flux_at
per channel, summed. Truth: flux_at on M_c (*) beam (zero residual, beam from
D's PSF) plus P3's noise_at on D's dirty image at that fit's centre.
SNR and d are in MFS units: the 8-channel sum / 8 / sigma (fixed 2026-12-08
after the first scoring, which divided the sum by sigma alone; see the note).
"""

import itertools
import json
import math
import sys
from pathlib import Path

import numpy as np
from scipy import stats as sst

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "e2-acceptance-scripts"))
from e1b_score import _gauss, _open, fit_cut, fit_psf_beam, restored_cut
from e2_score3c_a import channel_set, flux_at, inner, mad

NCH, SHIFT = 8, 1536
ARMS = ("G", "W1", "W2", "G6", "W6a", "W6b")
SNR_BINS = (10, 15, 25, 50, 200, math.inf)


def noise_at(ch, x0, y0):
    ix, iy = round(x0), round(y0)
    cut = restored_cut(ch["model"], ch["resid"], ix, iy, ch["beam"])
    yy, xx = np.mgrid[iy - 4 : iy + 5, ix - 4 : ix + 5]
    g = _gauss(xx, yy, *ch["beam"], x0, y0)
    return float((g * cut).sum() / (g * g).sum())


def st(v):
    v = np.asarray(v, float)
    if not len(v):
        return {"n": 0}
    return {"n": len(v), "median": float(np.median(v)), "robust_scatter": float(mad(v))}


def excess(s_gw, s_ww):
    return math.sqrt(max(0.0, s_gw**2 - s_ww**2 / 2))


def pair_block(rows, a, b, wa, wb):
    r = {"all": st([q[a] / q[b] for q in rows])}
    for lo, hi in itertools.pairwise(SNR_BINS):
        r[f"snr_{lo}_{hi}"] = st([q[a] / q[b] for q in rows if lo <= q["snr"] < hi])
    return r


def summary(rows, arms):
    p = {}
    names = [*arms, "T"]
    for a, b in itertools.combinations(names, 2):
        if b == "T" or a != "T":
            p[f"{a}/{b}"] = pair_block(rows, a, b, None, None)
    sc = {k: v["all"].get("robust_scatter") for k, v in p.items()}
    md = {k: v["all"].get("median") for k, v in p.items()}
    out = {"pairs": p}
    if {"G", "W1", "W2"} <= set(arms):
        s_gw = (sc["G/W1"] + sc["G/W2"]) / 2
        out["base"] = {
            "s_gw": s_gw,
            "s_ww": sc["W1/W2"],
            "e": excess(s_gw, sc["W1/W2"]),
        }
    if {"G6", "W6a", "W6b"} <= set(arms):
        s_gw = (sc["G6/W6a"] + sc["G6/W6b"]) / 2
        out["bounded"] = {
            "s_gw": s_gw,
            "s_ww": sc["W6a/W6b"],
            "e": excess(s_gw, sc["W6a/W6b"]),
        }
    out["truth"] = {a: {"scatter": sc[f"{a}/T"], "median": md[f"{a}/T"]} for a in arms}
    return out


def reading(s, n, rho, vs4):
    b, t = s["base"], s["truth"]
    v = {"V-S1": n >= 100, "V-S2": b["e"] >= 0.005, "V-S3": rho >= 0.3, "V-S4": vs4}
    if "bounded" not in s:
        return v, "not measured"
    e6, eb = s["bounded"]["e"], b["e"]
    if not all(v.values()):
        return v, "not reproduced"
    tr = (t["G6"]["scatter"] <= 1.1 * t["G"]["scatter"]
          and t["W6a"]["scatter"] <= 1.1 * t["W1"]["scatter"]
          and abs(t["G6"]["median"] - 1) <= abs(t["G"]["median"] - 1) + 0.002
          and abs(t["W6a"]["median"] - 1) <= abs(t["W1"]["median"] - 1) + 0.002)  # fmt: skip
    if e6 <= 0.005 and e6 <= 0.5 * eb:
        return v, "explains" if tr else "agree by a shared error"
    if e6 <= 0.75 * eb:
        return v, "partial"
    return v, "does not explain"


def main(root, a1_path, out, vs4="unset"):
    R = Path(root)
    arms = [a for a in ARMS if (R / a / "img-0007-residual.fits").exists()]
    w1res = _open(R / "W1" / "img-MFS-residual.fits")[0]
    sigma = float(mad(w1res[inner(w1res.shape)]))
    a1 = json.loads(Path(a1_path).read_text(encoding="utf-8"))
    s_e2n = a1["sigma_jy"]
    D = []
    for c in range(NCH):
        k = f"{c:04d}"
        beam = fit_psf_beam(_open(R / "D" / f"img-{k}-psf.fits")[0])
        m = _open(R / "truth" / f"M-{k}-model.fits")[0]
        d = _open(R / "D" / f"img-{k}-dirty.fits")[0]
        D.append({"truth": {"model": m, "resid": np.zeros_like(m), "beam": beam},
                  "noise": {"model": np.zeros_like(d), "resid": d, "beam": beam}})  # fmt: skip
    ch = {a: channel_set(lambda s, a=a: str(R / a / f"img-{s}"), NCH) for a in arms}
    rows = []
    for ps in a1["per_source"]:
        x, y = ps["x"] - SHIFT, ps["y"] - SHIFT
        S = Nn = 0.0
        for dc in D:
            t = dc["truth"]
            cut = restored_cut(t["model"], t["resid"], x, y, t["beam"])
            yy, xx = np.mgrid[y - 4 : y + 5, x - 4 : x + 5]
            amp, fx, fy = fit_cut(cut, xx, yy, t["beam"], float(cut[4, 4]), x, y)
            S += float(amp)
            Nn += noise_at(dc["noise"], float(fx), float(fy))
        f = ps["flux"]["base"]
        r = {"x": x, "y": y, "S": S, "N": Nn, "T": S + Nn, "snr": S / NCH / sigma,
             "e2n_snr": ps["snr"], "in_set1": ps["in_set1"], "in_set2": ps["in_set2"],
             "e2n_d_gw": (sum(f["G"]) - (sum(f["W1"]) + sum(f["W2"])) / 2) / s_e2n}  # fmt: skip
        for a in arms:
            r[a] = sum(flux_at(q, x, y) for q in ch[a])
        rows.append(r)
    kept = [r for r in rows if r["snr"] >= 10]
    res = {"sigma_jy": sigma, "n_sources_in": len(rows), "n": len(kept), "arms": arms}
    res["all"] = summary(kept, arms)
    if {"G", "W1", "W2"} <= set(arms):
        for r in kept:
            r["d_gw"] = (r["G"] - (r["W1"] + r["W2"]) / 2) / NCH / sigma
            r["d_ww"] = (r["W1"] - r["W2"]) / NCH / sigma
        rho = float(
            sst.spearmanr([r["d_gw"] for r in kept], [r["e2n_d_gw"] for r in kept])[0]
        )
        res["spearman_d_gw_sim_vs_e2n"] = rho
        res["spread_d_gw_sim"] = float(mad(np.array([r["d_gw"] for r in kept])))
        res["spread_d_ww_sim"] = float(mad(np.array([r["d_ww"] for r in kept])))
        top = sorted(kept, key=lambda r: -abs(r["e2n_d_gw"]))[: len(kept) // 3]
        res["e2n_top_third"] = summary(top, arms)
        if {"G6", "W6a"} <= set(arms):
            for r in kept:
                r["d_gw6"] = (r["G6"] - (r["W6a"] + r.get("W6b", r["W6a"])) / 2) / NCH / sigma
            res["spearman_d_gw6_vs_d_gw"] = float(
                sst.spearmanr([r["d_gw6"] for r in kept], [r["d_gw"] for r in kept])[0]
            )
        v, rd = reading(
            res["all"], len(kept), rho, {"met": True, "failed": False}.get(vs4, None)
        )
        res["validity"], res["reading"] = v, rd
    res["rows"] = rows
    Path(out).write_text(json.dumps(res, indent=1), encoding="utf-8")
    a = res["all"]
    print(f"sigma {sigma:.3e} n {len(kept)} of {len(rows)}")
    for k, v in a["pairs"].items():
        print(
            f"{k:10s} median {v['all']['median']:.4f} scatter {100 * v['all']['robust_scatter']:.3f} %"
        )
    for k in ("base", "bounded"):
        if k in a:
            print(k, {q: round(100 * w, 3) for q, w in a[k].items()}, "(%)")
    for k in (
        "spearman_d_gw_sim_vs_e2n",
        "spearman_d_gw6_vs_d_gw",
        "validity",
        "reading",
    ):
        if k in res:
            print(k, res[k])


if __name__ == "__main__":
    main(*sys.argv[1:])
