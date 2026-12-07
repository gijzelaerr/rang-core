"""Tier 0 of research/gate3c-attrib.md (section 3): the E2-N gate 3c excess
read again on the existing GeMClean (G) and WSClean (W1, W2) FITS, with the
gate's scorer helpers unchanged.

    python attrib.py IN_DIR OUT.json

IN_DIR holds G/ (GeMClean's image-*), W1/ and W2/ (WSClean's
ASKAPJ1745-clean-*) and the scores g3c-w1.json, g3c-w2.json. Variants:
base (the scorer's flux_at), LS (own local background removed), RES (residual
replaced by dirty - PSF (*) model), FIT (fixed-centre linear amplitude).
"""

import itertools
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
from scipy import ndimage
from scipy.signal import fftconvolve

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "e2-acceptance-scripts"))
from e1b_score import _gauss, _open, fit_cut, fit_psf_beam
from e2_score3c_a import flux_at

NCH = 8
ARMS = ("G", "W1", "W2")
STEM = {
    "G": "G/image-{c}",
    "W1": "W1/ASKAPJ1745-clean-{c}",
    "W2": "W2/ASKAPJ1745-clean-{c}",
}
VARIANTS = ("base", "LS", "RES", "FIT")
SNR_BINS = (10, 15, 25, 50, 200, math.inf)
LS_FWHM_PX = 77.0


def mad(x):
    x = np.asarray(x, float)
    return float(1.4826 * np.median(np.abs(x - np.median(x))))


def kernel(beam):
    k = math.ceil(5 * beam[0])
    yy, xx = np.mgrid[-k : k + 1, -k : k + 1]
    return _gauss(xx, yy, *beam), k


def restored_box(model, resid, ix, iy, beam, h):
    """(2h+1)^2 pixels of resid + model (*) beam around (ix, iy), as restored_cut."""
    kern, k = kernel(beam)
    r = h + k
    m = model[iy - r : iy + r + 1, ix - r : ix + r + 1]
    return (
        fftconvolve(m, kern, mode="valid")
        + resid[iy - h : iy + h + 1, ix - h : ix + h + 1]
    )


def lin_amp(cut, xx, yy, beam, x0, y0):
    g = _gauss(xx, yy, *beam, x0, y0)
    return float((g * cut).sum() / (g * g).sum())


def psf_conv(model, psf):
    py, px = np.unravel_index(int(np.argmax(psf)), psf.shape)
    full = fftconvolve(model, psf / psf[py, px], mode="full")
    ny, nx = model.shape
    return full[py : py + ny, px : px + nx]


def radius_mask(h, shape, deg=0.7):
    yy, xx = np.mgrid[: shape[0], : shape[1]]
    dx = (xx - (h["CRPIX1"] - 1)) * abs(h["CDELT1"])
    dy = (yy - (h["CRPIX2"] - 1)) * abs(h["CDELT2"])
    return np.hypot(dx, dy) <= deg


def stats(fl, set1, set2, matched, snr):
    """Section 7's statistics from per-source channel-summed fluxes fl[arm][key]."""

    def ratio(a, b, keys):
        return np.array([fl[a][k] / fl[b][k] for k in keys])

    r1, r2 = ratio("G", "W1", set1), ratio("G", "W2", set2)
    rww = ratio("W2", "W1", matched)
    s1, s2, sww = mad(r1), mad(r2), mad(rww)
    sgw = (s1 + s2) / 2
    bins = {}
    for tag, (a, b) in {
        "G/W1": ("G", "W1"),
        "G/W2": ("G", "W2"),
        "W2/W1": ("W2", "W1"),
    }.items():
        rr = ratio(a, b, matched)
        out = []
        for lo, hi in itertools.pairwise(SNR_BINS):
            v = [x for s, x in zip(snr, rr, strict=True) if lo <= s < hi]
            out.append({"snr": [lo, None if math.isinf(hi) else hi], "n": len(v),
                        "scatter": mad(v) if len(v) >= 3 else None})  # fmt: skip
        bins[tag] = out
    return {"s1": s1, "n1": len(set1), "s2": s2, "n2": len(set2), "s_GW": sgw,
            "m_GW": float((np.median(r1) + np.median(r2)) / 2), "s_WW": sww,
            "m_WW": float(np.median(rww)), "n_matched": len(matched),
            "excess": math.sqrt(max(0.0, sgw**2 - sww**2 / 2)), "snr_bins": bins}  # fmt: skip


def reading(ev, eref):
    if ev <= 0.005:
        return "carries"
    if ev <= 0.75 * eref:
        return "partial"
    return "does not carry"


def main(in_dir, out_path):
    t0 = time.time()
    d = Path(in_dir)
    sc1 = json.loads((d / "g3c-w1.json").read_text("utf-8"))
    sc2 = json.loads((d / "g3c-w2.json").read_text("utf-8"))
    inner = {i: {(s["x"], s["y"]): s for s in sc["compact"]["sources"]
                 if s.get("in_0p7deg") and s.get("ratio") is not None}
             for i, sc in ((1, sc1), (2, sc2))}  # fmt: skip
    set1, set2 = sorted(inner[1]), sorted(inner[2])
    matched = sorted(set(set1) & set(set2))
    keys = sorted(set(set1) | set(set2))
    sigma = float(sc1["compact"]["sigma_jy"])
    bmaj = float(sc1["compact"]["beam_major_pix"])
    snr = [inner[1][k]["snr"] for k in matched]
    r_in, r_out = 3 * bmaj, 8 * bmaj
    h = math.ceil(r_out) + 1
    yy, xx = np.mgrid[-h : h + 1, -h : h + 1]
    ann = (np.hypot(xx, yy) >= r_in) & (np.hypot(xx, yy) <= r_out)

    per = {v: {a: {k: [] for k in keys} for a in ARMS} for v in VARIANTS}
    dec = {a: {k: {"model": [], "resid": []} for k in keys} for a in ARMS}
    bg = {a: {k: [] for k in keys} for a in ARMS}
    beams, irms, repro = {a: [] for a in ARMS}, {a: [] for a in ARMS}, []
    restored_sum = {a: None for a in ARMS}
    inner_mask = None
    for c in range(NCH):
        cc = f"{c:04d}"
        for a in ARMS:
            stem = d / STEM[a].format(c=cc)
            model = _open(Path(f"{stem}-model.fits"))[0]
            resid = _open(Path(f"{stem}-residual.fits"))[0]
            dirty, hdr, _ = _open(Path(f"{stem}-dirty.fits"))
            psf = _open(Path(f"{stem}-psf.fits"))[0]
            beam = fit_psf_beam(psf)
            beams[a].append([float(v) for v in beam])
            if inner_mask is None:
                inner_mask = radius_mask(hdr, model.shape)
            conv = psf_conv(model, psf)
            del psf
            resid_star = dirty - conv
            imap = dirty - resid - conv
            irms[a].append(float(np.sqrt(np.mean(imap[inner_mask] ** 2)) / sigma))
            del imap, conv, dirty
            kern, _ = kernel(beam)
            rest = fftconvolve(model, kern, mode="same") + resid
            restored_sum[a] = (
                rest if restored_sum[a] is None else restored_sum[a] + rest
            )
            del rest
            ch = {"model": model, "resid": resid, "beam": beam}
            ch_res = {"model": model, "resid": resid_star, "beam": beam}
            for x, y in keys:
                fb = flux_at(ch, float(x), float(y))
                per["base"][a][(x, y)].append(fb)
                per["RES"][a][(x, y)].append(flux_at(ch_res, float(x), float(y)))
                box = restored_box(model, resid, x, y, beam, h)
                cut = box[h - 4 : h + 5, h - 4 : h + 5]
                cy, cx = np.mgrid[y - 4 : y + 5, x - 4 : x + 5]
                b = float(np.median(box[ann]))
                bg[a][(x, y)].append(b)
                lc = cut - b
                per["LS"][a][(x, y)].append(
                    float(
                        fit_cut(lc, cx, cy, beam, float(lc[4, 4]), float(x), float(y))[
                            0
                        ]
                    )
                )
                per["FIT"][a][(x, y)].append(
                    lin_amp(cut, cx, cy, beam, float(x), float(y))
                )
                mcut = cut - resid[y - 4 : y + 5, x - 4 : x + 5]
                dec[a][(x, y)]["model"].append(
                    lin_amp(mcut, cx, cy, beam, float(x), float(y))
                )
                dec[a][(x, y)]["resid"].append(
                    lin_amp(
                        resid[y - 4 : y + 5, x - 4 : x + 5],
                        cx,
                        cy,
                        beam,
                        float(x),
                        float(y),
                    )
                )
                sc = sc1 if (x, y) in inner[1] else sc2
                src = (inner[1] if (x, y) in inner[1] else inner[2])[(x, y)]
                stored = src["rang_jy" if a == "G" else "wsclean_jy"][c]
                if a == "G" or (a == "W1" and sc is sc1) or (a == "W2" and sc is sc2):
                    repro.append(abs(fb - stored) / max(abs(stored), 1e-12))
            del model, resid, resid_star, ch, ch_res
        print(f"channel {c} done, {time.time() - t0:.0f} s", flush=True)

    fl = {
        v: {a: {k: float(np.sum(per[v][a][k])) for k in keys} for a in ARMS}
        for v in VARIANTS
    }
    res = {"variants": {v: stats(fl[v], set1, set2, matched, snr) for v in VARIANTS}}
    base = res["variants"]["base"]
    eref = base["excess"]
    # section 7's reading.json: s1 0.0112552, s2 0.0128418, s_WW 0.0094235, e 0.0100382
    va = (abs(base["s1"] - 0.0112552) <= 1e-4 and abs(base["s2"] - 0.0128418) <= 1e-4
          and abs(base["s_WW"] - 0.0094235) <= 1e-4 and abs(eref - 0.0100382) <= 2e-4)  # fmt: skip
    res["validity"] = {"V_a": va, "e_ref": eref,
                       "flux_reproduction_max_rel": float(max(repro)) if repro else None,
                       "n_repro": len(repro)}  # fmt: skip
    for v in ("LS", "RES", "FIT"):
        res["variants"][v]["reading"] = (
            reading(res["variants"][v]["excess"], eref) if va else "no reading (V-a)"
        )
    # A0: beams
    bm = np.array([beams[a] for a in ARMS])  # arm, chan, (smaj, smin, pa)
    rel = np.abs(bm[1:, :, :2] - bm[0, :, :2]) / bm[0, :, :2]
    res["A0_beams"] = {"beams": beams, "max_rel_axis_diff_vs_G": float(rel.max()),
                       "flag": bool(rel.max() > 1e-3)}  # fmt: skip
    # beside: background, I rms, decomposition, large-scale map
    m = matched
    dbg_gw = np.array([(np.sum(bg["G"][k]) - (np.sum(bg["W1"][k]) + np.sum(bg["W2"][k])) / 2)
                       / NCH / sigma for k in m])  # fmt: skip
    dbg_ww = np.array(
        [(np.sum(bg["W1"][k]) - np.sum(bg["W2"][k])) / NCH / sigma for k in m]
    )
    fb = fl["base"]
    d_gw = np.array(
        [(fb["G"][k] - (fb["W1"][k] + fb["W2"][k]) / 2) / NCH / sigma for k in m]
    )
    d_ww = np.array([(fb["W1"][k] - fb["W2"][k]) / NCH / sigma for k in m])
    res["background"] = {"spread_dbg_gw": mad(dbg_gw), "spread_dbg_ww": mad(dbg_ww),
                         "pearson_dbg_gw_vs_d_gw": float(np.corrcoef(dbg_gw, d_gw)[0, 1]),
                         "pearson_dbg_ww_vs_d_ww": float(np.corrcoef(dbg_ww, d_ww)[0, 1]),
                         "spread_d_gw": mad(d_gw), "spread_d_ww": mad(d_ww)}  # fmt: skip
    res["I_rms_over_sigma_inner"] = irms

    def term(t):
        g = np.array([(np.sum(dec["G"][k][t]) - (np.sum(dec["W1"][k][t]) + np.sum(dec["W2"][k][t])) / 2)
                      / NCH / sigma for k in m])  # fmt: skip
        w = np.array(
            [
                (np.sum(dec["W1"][k][t]) - np.sum(dec["W2"][k][t])) / NCH / sigma
                for k in m
            ]
        )
        return g, w

    mg, mw = term("model")
    rg, rw = term("resid")
    res["decomposition"] = {"spread_model_gw": mad(mg), "spread_resid_gw": mad(rg),
                            "spread_model_ww": mad(mw), "spread_resid_ww": mad(rw),
                            "pearson_model_resid_gw": float(np.corrcoef(mg, rg)[0, 1]),
                            "pearson_model_resid_ww": float(np.corrcoef(mw, rw)[0, 1])}  # fmt: skip
    s = LS_FWHM_PX / (2 * math.sqrt(2 * math.log(2)))
    rs = {a: restored_sum[a] / NCH for a in ARMS}
    lgw = ndimage.gaussian_filter(rs["G"] - (rs["W1"] + rs["W2"]) / 2, s)
    lww = ndimage.gaussian_filter(rs["W1"] - rs["W2"], s)
    res["large_scale_map"] = {"fwhm_px": LS_FWHM_PX,
                              "rms_gw_over_sigma": float(np.sqrt(np.mean(lgw[inner_mask] ** 2)) / sigma),
                              "rms_ww_over_sigma": float(np.sqrt(np.mean(lww[inner_mask] ** 2)) / sigma)}  # fmt: skip
    res["sigma_jy"], res["beam_major_pix"], res["seconds"] = (
        sigma,
        bmaj,
        time.time() - t0,
    )
    Path(out_path).write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"validity": res["validity"], **{v: {k: res["variants"][v].get(k) for k in
          ("s_GW", "s_WW", "excess", "reading")} for v in VARIANTS}}))  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
