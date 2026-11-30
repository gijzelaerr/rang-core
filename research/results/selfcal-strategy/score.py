# SPDX-License-Identifier: MIT
"""Scorer of the selfcal-strategy arms (research/selfcal-strategy.md sections 5
and 6). Written and committed before any arm ran.

    python score.py sources D_FINAL_DIR OUT/sources.json
    python score.py score ROOT OUT/score.json [--d-final DIR] [--wsclean DIR]

`sources` lists the brightest 30 isolated compact sources of D's own final
selfcal image (section 5) before any arm exists. `score` reads every arm under
ROOT/<arm>/cut.ms.rang-run/ (A0, A3, A4, A6, Ac) and writes M1-M10 and the
decision per arm. Reuses e2_score3c_a.py's `mad`, `inner`, `radius_deg`,
`channel_set`, `flux_at` and `_open`; `offsource` is e2_rows_a.py's, copied
(that module imports E2-N's post chain).
"""

import json
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "e2-acceptance-scripts"))
import e2_score3c_a as s

RADIUS_DEG = 1.0
N_SOURCES = 30
MIN_SOURCES = 10
ARMS = ("A0", "A3", "A4", "A6", "Ac")
OPTIONS = {"A3": ("P3",), "A4": ("P4",), "A6": ("P6",), "Ac": ("P3", "P4", "P6")}
FIELD = "ILTJ153010"
NCH = 8
TOL = {
    "rms_ratio_max": 1.05,
    "dr_ratio_min": 0.95,
    "flux_median": 0.01,
    "flux_scatter": 0.01,
    "pos_median_pix": 0.1,
    "pos_max_pix": 0.5,
    "phase_median_deg": 1.0,
    "phase_p95_deg": 3.0,
    "amp_median": 0.01,
    "amp_p95": 0.03,
    "saving_min": 0.10,
}


def offsource(images, residual, radius_deg=RADIUS_DEG):
    """e2_rows_a.offsource: rms and peak of each restored image within
    `radius_deg`, outside the sources of all of them (the mean of the images
    above 5 sigma, 1.4826 MAD of `residual` over the inner two-thirds,
    dilated by 2 beams)."""
    from scipy import ndimage

    h = images[0][1]
    shape = images[0][0].shape
    sigma = s.mad(residual[s.inner(shape)])
    bmaj = h["BMAJ"] / abs(h["CDELT2"])
    mean = sum(a for a, _ in images) / len(images)
    mask = ndimage.binary_dilation(
        mean > 5 * sigma, iterations=max(1, math.ceil(2 * bmaj))
    )
    inside = s.radius_deg(h, shape) <= radius_deg
    use = inside & ~mask
    out = []
    for a, _ in images:
        rms = float(np.sqrt(np.mean(a[use] ** 2)))
        peak = float(a[inside].max())
        out.append({"rms_jy": rms, "peak_jy": peak, "dynamic_range": peak / rms})
    return out, {"sigma_jy": sigma, "pixels": int(use.sum())}


def wcs_of(h):
    from astropy.wcs import WCS

    return WCS(h).celestial


def mfs(d, kind):
    # _open returns (data, header, wcs); amendment 5: the scorer uses the first two.
    return s._open(Path(d) / f"image-MFS-{kind}.fits")[:2]


def sources(d_final, out):
    from scipy import ndimage

    img, h = mfs(d_final, "image")
    res = mfs(d_final, "residual")[0]
    sigma = s.mad(res[s.inner(res.shape)])
    bmaj = h["BMAJ"] / abs(h["CDELT2"])
    size = max(3, int(2 * bmaj) | 1)
    peaks = (img == ndimage.maximum_filter(img, size=size)) & (img >= 10 * sigma)
    rad = s.radius_deg(h, img.shape)
    ys, xs = np.nonzero(peaks)
    cand = list(zip(xs.tolist(), ys.tolist(), img[ys, xs].tolist(), strict=True))
    iso = [(x, y, v) for x, y, v in cand
           if rad[y, x] <= RADIUS_DEG
           and not any((x2, y2) != (x, y) and math.hypot(x2 - x, y2 - y) < 5 * bmaj
                       for x2, y2, _ in cand)]  # fmt: skip
    iso.sort(key=lambda c: -c[2])
    w = wcs_of(h)
    chosen = []
    for x, y, v in iso[:N_SOURCES]:
        sky = w.pixel_to_world(x, y)
        chosen.append({"ra_deg": float(sky.ra.deg), "dec_deg": float(sky.dec.deg),
                       "d_peak_jy": float(v), "d_snr": float(v / sigma),
                       "radius_deg": float(rad[y, x])})  # fmt: skip
    rec = {"rule": "research/selfcal-strategy.md 5", "image": str(Path(d_final)),
           "sigma_jy": sigma, "beam_major_pix": bmaj, "candidates": len(cand),
           "isolated_within_1deg": len(iso), "sources": chosen}  # fmt: skip
    Path(out).write_text(json.dumps(rec, indent=1) + "\n")
    print(json.dumps({k: rec[k] for k in ("candidates", "isolated_within_1deg")}))


def arm_dirs(root, arm):
    run = Path(root) / arm / "cut.ms.rang-run"
    base = run / "selfcal" / FIELD
    return run, base


def peak_near(img, x, y, r=2):
    ix, iy = round(x), round(y)
    box = img[iy - r : iy + r + 1, ix - r : ix + r + 1]
    j, i = np.unravel_index(int(np.argmax(box)), box.shape)
    return ix - r + i, iy - r + j


def centroid(img, x, y):
    """Flux-weighted centroid of the 3 x 3 pixels about the peak near (x, y)."""
    px, py = peak_near(img, x, y)
    box = img[py - 1 : py + 2, px - 1 : px + 2]
    yy, xx = np.mgrid[py - 1 : py + 2, px - 1 : px + 2]
    w = np.clip(box, 0, None)
    return float((w * xx).sum() / w.sum()), float((w * yy).sum() / w.sum())


def gains_cmp(a_store, b_store, name):
    from rang import cal_selfcal

    ga, fa, ta, _, _ = cal_selfcal.read_store(a_store, name)
    gb, fb, tb, _, _ = cal_selfcal.read_store(b_store, name)
    if ga.shape != gb.shape or not np.allclose(ta, tb):
        return {"comparable": False, "shape": [list(ga.shape), list(gb.shape)]}
    ok = ~fa & ~fb & np.isfinite(ga).all(-1) & np.isfinite(gb).all(-1)
    ok = np.broadcast_to(ok[..., None], ga.shape)
    dphi = np.degrees(np.abs(np.angle(ga[ok] * np.conj(gb[ok]))))
    damp = np.abs(np.abs(ga[ok]) - np.abs(gb[ok])) / np.abs(gb[ok])
    return {"comparable": True, "cells": int(ok.sum()),
            "phase_median_deg": float(np.median(dphi)), "phase_p95_deg": float(np.percentile(dphi, 95)),
            "amp_median": float(np.median(damp)), "amp_p95": float(np.percentile(damp, 95))}  # fmt: skip


def walls(run):
    summ = json.loads((run / "selfcal" / "summary.json").read_text())
    state = json.loads((run / "state.json").read_text())
    (f,) = summ["fields"]
    out = {"stage_seconds": state["stages"]["selfcal"].get("seconds")}
    for r in f["rounds"]:
        k = r["round"]
        out[f"round{k}_image"] = r["image"]["wall_seconds"]
        out[f"round{k}_model"] = r["model"]["wall_seconds"]
        out[f"round{k}_solve"] = r["solve"]["wall_seconds"]
        out[f"round{k}_apply"] = r["apply"]["wall_seconds"]
    out["final_image"] = f["final_image"]["wall_seconds"]
    if "average_copy" in summ:
        out["copy"] = summ["average_copy"]["wall_seconds"]
    clean = [r["image"]["clean"] for r in f["rounds"]] + [f["final_image"]["clean"]]
    starts = [r["image"].get("start_model") for r in f["rounds"]]
    starts.append(f["final_image"].get("start_model"))
    return out, clean, starts, summ


def score(root, out, d_final=None, wsclean=None):
    srcs = json.loads((Path(out).parent / "sources.json").read_text())["sources"]
    run0, base0 = arm_dirs(root, "A0")
    a0_img = mfs(base0 / "final", "image")
    a0_res = mfs(base0 / "final", "residual")[0]
    h0 = a0_img[1]
    w0 = wcs_of(h0)
    sigma0 = s.mad(a0_res[s.inner(a0_res.shape)])
    margin = 12
    kept = []
    for src in srcs:
        x, y = map(float, w0.world_to_pixel_values(src["ra_deg"], src["dec_deg"]))
        if not (
            margin <= x < h0["NAXIS1"] - margin and margin <= y < h0["NAXIS2"] - margin
        ):
            continue
        px, py = peak_near(a0_img[0], x, y)
        if a0_img[0][py, px] >= 10 * sigma0:
            kept.append({**src, "x": float(x), "y": float(y)})
    walls0, clean0, _, _ = walls(run0)
    a0_ch = s.channel_set(lambda c: base0 / "final" / f"image-{c}", NCH)
    rec = {"tolerances": TOL, "sources_listed": len(srcs), "sources_kept": len(kept),
           "a0_sigma_jy": sigma0, "arms": {}}  # fmt: skip
    rec["validity"] = {
        # P3 changes something when either round image ran past 2 cycles (amendment 3).
        "P3": any(c and c["major_cycles"] > 2 for c in clean0[:-1]),
        "a0_round_major_cycles": [c and c["major_cycles"] for c in clean0],
    }
    for arm in ARMS:
        run, base = arm_dirs(root, arm)
        if not (run / "selfcal" / "summary.json").is_file():
            rec["arms"][arm] = {"status": "not run"}
            continue
        wl, clean, starts, summ = walls(run)
        img = mfs(base / "final", "image")
        r = {"walls": wl, "clean": clean, "start_models": starts}
        r["saving_fraction"] = (
            1 - wl["stage_seconds"] / walls0["stage_seconds"]
            if wl["stage_seconds"] and walls0["stage_seconds"] else None
        )  # fmt: skip
        # M7: selfcal's own row (final over image 1).
        im1 = mfs(base / "round-1", "image")
        m7, _ = offsource([im1, img], mfs(base / "round-1", "residual")[0])
        r["M7_final_over_image1"] = m7[1]["rms_jy"] / m7[0]["rms_jy"]
        if arm != "A0":
            s.same_grid(img, a0_img, f"{arm} final")
            m12, info = offsource([img, a0_img], a0_res)
            rms = m12[0]["rms_jy"] / m12[1]["rms_jy"]
            dr = m12[0]["dynamic_range"] / m12[1]["dynamic_range"]
            r["M1"] = {"ratio": rms, "arm": m12[0], "a0": m12[1], **info,
                       "met": rms <= TOL["rms_ratio_max"]}  # fmt: skip
            r["M2"] = {"ratio": dr, "met": dr >= TOL["dr_ratio_min"]}
            if len(kept) >= MIN_SOURCES:
                ch = s.channel_set(lambda c, b=base: b / "final" / f"image-{c}", NCH)
                ratios, offs, per = [], [], []
                for src in kept:
                    fa = sum(s.flux_at(c, src["x"], src["y"]) for c in ch)
                    fb = sum(s.flux_at(c, src["x"], src["y"]) for c in a0_ch)
                    ca = centroid(img[0], src["x"], src["y"])
                    cb = centroid(a0_img[0], src["x"], src["y"])
                    off = math.hypot(ca[0] - cb[0], ca[1] - cb[1])
                    ratios.append(fa / fb)
                    offs.append(off)
                    per.append(
                        {"ra_deg": src["ra_deg"], "ratio": fa / fb, "offset_pix": off}
                    )
                med, sc = float(np.median(ratios)), s.mad(ratios)
                r["M3"] = {"median": med, "robust_scatter": sc, "n": len(ratios),
                           "met": abs(med - 1) <= TOL["flux_median"] and sc <= TOL["flux_scatter"]}  # fmt: skip
                r["M4"] = {"median_pix": float(np.median(offs)), "max_pix": float(max(offs)),
                           "met": float(np.median(offs)) <= TOL["pos_median_pix"]
                           and max(offs) <= TOL["pos_max_pix"]}  # fmt: skip
                r["sources"] = per
            else:
                r["M3"] = r["M4"] = {
                    "met": None,
                    "reason": "fewer than 10 sources kept",
                }
            g5 = gains_cmp(
                base / "round-2" / "gains.qc", base0 / "round-2" / "gains.qc", "Sa"
            )
            g5["met"] = bool(g5.get("comparable")) and (
                g5["phase_median_deg"] <= TOL["phase_median_deg"]
                and g5["phase_p95_deg"] <= TOL["phase_p95_deg"]
                and g5["amp_median"] <= TOL["amp_median"]
                and g5["amp_p95"] <= TOL["amp_p95"]
            )
            r["M5"] = g5
            r["M8_round1_gains"] = gains_cmp(
                base / "round-1" / "gains.qc", base0 / "round-1" / "gains.qc", "Sp"
            )
            valid = True
            if "P3" in OPTIONS[arm] and not rec["validity"]["P3"]:
                valid = False
            if "P4" in OPTIONS[arm] and summ.get("average_copy", {}).get("factor") != 4:
                valid = False
            if "P6" in OPTIONS[arm] and not (starts[1] and starts[2]):
                valid = False
            mets = [r[k]["met"] for k in ("M1", "M2", "M3", "M4", "M5")]
            if not valid:
                r["decision"] = "not tested"
            elif any(m is None for m in mets):
                r["decision"] = "not checked"
            elif all(mets):
                saving = r["saving_fraction"]
                r["decision"] = ("pass" if saving is not None and saving >= TOL["saving_min"]
                                 else "pass, no measured saving")  # fmt: skip
            else:
                r["decision"] = "fail"
        rec["arms"][arm] = r
    # M9: A0's positions against D's final image and WSClean's (reported).
    m9 = {}
    for tag, d in (("d_final", d_final), ("wsclean", wsclean)):
        if d is None:
            continue
        path = Path(d)
        p = path / "image-MFS-image.fits" if tag == "d_final" else path
        if not p.is_file():
            m9[tag] = "missing"
            continue
        o_img, oh, _ = s._open(p)
        wo = wcs_of(oh)
        offs = []
        for src in kept:
            cx, cy = centroid(a0_img[0], src["x"], src["y"])
            sky = w0.pixel_to_world(cx, cy)
            ox, oy = wo.world_to_pixel(sky)
            qx, qy = centroid(o_img, float(ox), float(oy))
            osky = wo.pixel_to_world(qx, qy)
            offs.append(float(sky.separation(osky).arcsec))
        m9[tag] = {"median_arcsec": float(np.median(offs)) if offs else None,
                   "max_arcsec": float(max(offs)) if offs else None, "n": len(offs)}  # fmt: skip
    rec["M9"] = m9
    Path(out).write_text(json.dumps(rec, indent=1, default=float) + "\n")
    print(
        json.dumps(
            {a: v.get("decision", v.get("status")) for a, v in rec["arms"].items()}
        )
    )


def main(argv):
    if argv[0] == "sources":
        sources(argv[1], argv[2])
    elif argv[0] == "score":
        opts = dict(zip(argv[3::2], argv[4::2], strict=True))
        score(argv[1], argv[2], opts.get("--d-final"), opts.get("--wsclean"))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
