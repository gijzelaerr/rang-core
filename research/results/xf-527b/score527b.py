# SPDX-License-Identifier: MIT
"""Issue #527: score xf527b.py's arms and CASA's Xf by the frozen rule of
research/xf-527b.md, and finish step 0's anchors.

    python -I score527b.py ROOT OUT

ROOT holds `in/<block>/{ms,tables}`; OUT holds xf527b.py's `<block>.json`
and `<block>/xf527b.npz`, and casa527b.py's `<block>/casa_xf.npz`. Writes
OUT/score.json (compact statistics only: no spectra)."""

import json
import sys
from pathlib import Path

import numpy as np

from rang import cal_pol, calmodels
from rang.core_ms import open_table
from rang.formats import caltable

BLOCKS = {
    "1674958555": ("3C286", 702.0, None, "linear"),
    "1697172839": ("3C138", 848.4, (760.0, 828.0), "linearvalid"),
    "1698562253": ("3C286", 731.2, None, "linearvalid"),
    "1700804152": ("3C286", 746.6, None, "linear"),
}
PRE = ["K", "G", "B", "Gpol", "Kcross"]


def wrap(a, period=360.0):
    return (np.asarray(a) + period / 2) % period - period / 2


def col(path, name, row=None):
    with open_table(path) as t:
        return t.getcol(name)


def anchors(root, b, src, interp1):
    ms = root / "in" / b / "ms"
    names = [str(n) for n in col(ms / "ANTENNA", "NAME")]
    fields = [str(n) for n in col(ms / "FIELD", "NAME")]
    out = {"ms_antennas": len(names), "ms_fields": fields}
    tabs = {}
    for n in PRE + ["Df", "Xf"]:
        p = root / "in" / b / "tables" / n
        tn = [str(x) for x in col(p / "ANTENNA", "NAME")]
        tf = [str(x) for x in col(p / "FIELD", "NAME")]
        fid = sorted(int(x) for x in np.unique(col(p, "FIELD_ID")))
        tabs[n] = {
            "antennas_match_ms_order": tn == names,
            "field_ids": fid,
            "field_names": [tf[i] for i in fid if i < len(tf)],
        }
    out["tables"] = tabs
    ra = np.asarray(col(ms / "FEED", "RECEPTOR_ANGLE"), float)
    out["feed_receptor_angle_deg"] = sorted({round(float(x), 3) for x in np.rad2deg(ra).ravel()})
    # flag fraction after pre-apply, the Xf solve's own selection
    nu = np.asarray(col(ms / "SPECTRAL_WINDOW", "CHAN_FREQ")[0], float)
    ctypes = [int(c) for c in col(ms / "POLARIZATION", "CORR_TYPE")[0]]
    stokes = calmodels.caracal_xcal(src).stokes(nu)
    model = np.ascontiguousarray(calmodels.correlations(stokes[None], ctypes), np.complex64)
    nrow = len(col(ms, "TIME"))
    tabs_r = [caltable.read(root / "in" / b / "tables" / n) for n in PRE]
    ld = cal_pol.load(
        ms, field_id=0, solved="Xf", solint="inf", combine="scan", uvrange=">150",
        gaintable=tabs_r, interp=[interp1] * 4 + ["nearest"],
        receptor_angle=float(np.deg2rad(-90.0)), frame="casa",
        model=np.broadcast_to(model, (nrow, len(nu), 4)), weight_column=None,
    )  # fmt: skip
    used = ld.flag | ld.flag_row[:, None, None]
    out["flag_fraction_after_preapply"] = round(float(used.mean()), 4)
    out["raw_flag_fraction"] = round(float(np.asarray(col(ms, "FLAG")).mean()), 4)
    return out, model[0]


def model_check(casa_row0, rang_model):
    """CASA setjy MODEL_DATA row 0 (corr, chan) against rang's nrao model
    correlations (chan, corr): max relative difference per correlation."""
    c = np.asarray(casa_row0).T
    r = np.asarray(rang_model)
    scale = np.max(np.abs(r[:, [0, 3]]), axis=1, keepdims=True)
    d = np.abs(c - r) / scale
    return [round(float(x), 6) for x in d.max(axis=0)]


def score_block(root, out, b):
    src, flip, lw, interp1 = BLOCKS[b]
    rec = json.loads((out / f"{b}.json").read_text(encoding="utf-8"))
    z = np.load(out / b / "xf527b.npz")
    c = np.load(out / b / "casa_xf.npz")
    nu = z["nu_mhz"]
    L = rec["upper_line"]
    line = L["a_deg"] + L["b_deg_per_mhz"] * (nu - 800.0)
    lower = (nu >= lw[0]) & (nu <= lw[1]) if lw else (nu >= flip - 100) & (nu <= flip - 20)
    a, rang_model = anchors(root, b, src, interp1)
    a.update(rec["anchor"])
    a["scored"] = abs(rec["anchor"]["flip_shift_mhz"]) <= 10.0
    cx, cok = c["x"], ~c["flag"]
    s = lower & cok
    casa_off = float(np.mean(np.abs(wrap(np.angle(cx, deg=True) - line))[s] > 90))
    cmp = {}
    for arm in ("nrao_calwt", "nrao"):
        x, ok = z["x_" + arm], z["ok_" + arm]
        both = ok & cok
        d = np.abs(wrap(np.angle(cx * np.conj(x), deg=True)))[both]
        cmp[arm] = {
            "median_deg": round(float(np.median(d)), 4),
            "p95_deg": round(float(np.percentile(d, 95)), 3),
            "max_deg": round(float(d.max()), 2),
            "max_at_mhz": round(float(nu[both][np.argmax(d)]), 1),
            "channels": int(both.sum()),
            "flag_only_rang": int((ok & ~cok).sum()),
            "flag_only_casa": int((cok & ~ok).sum()),
        }
    arms = rec["arms"]
    reproduced = arms["nrao"]["lower_off_branch"] >= 0.5
    casa_agrees = casa_off >= 0.5 and cmp["nrao_calwt"]["median_deg"] <= 1.0
    rm_off = arms["rm"]["lower_off_branch"]
    # angle test per scan, both readings of "the lower band's measured chi"
    angle = {}
    for reading, key in (("lower_window", "lower_window_resid_rms_deg"),
                         ("lower_band", "lower_band_resid_rms_deg")):  # fmt: skip
        per = {}
        for sc, f in rec["chi_fit"].items():
            lim = max(5.0, 2 * f["lower_window_pred_sigma_deg"])
            per[sc] = {"rms_deg": round(f[key], 2), "limit_deg": round(lim, 2),
                       "pass": f[key] <= lim}  # fmt: skip
        angle[reading] = {"per_scan": per, "pass": all(v["pass"] for v in per.values())}
    if rm_off >= 0.5:
        hrm = "refuted"
    elif rm_off > 0.05:
        hrm = "partial"
    elif angle["lower_window"]["pass"] and angle["lower_band"]["pass"]:
        hrm = "supported"
    elif angle["lower_window"]["pass"]:
        hrm = "supported on the lower-window reading only"
    else:
        hrm = "not supported: off-branch met, angle extrapolation fails"
    return {
        "block": b,
        "source": src,
        "anchor": a,
        "model_max_rel_diff_casa_vs_rang_per_corr": model_check(c["model_row0"], rang_model),
        "casa_interp": "linear" if interp1 == "linearvalid" else interp1,
        "rang_interp": interp1,
        "lower_window_mhz": list(lw) if lw else [flip - 100, flip - 20],
        "nrao_lower_off": arms["nrao"]["lower_off_branch"],
        "casa_lower_off": round(casa_off, 3),
        "casa_vs_rang": cmp,
        "rm_lower_off": rm_off,
        "chi0_lower_off": arms["chi0"]["lower_off_branch"],
        "chi0_removes_flip": arms["chi0"]["lower_off_branch"] <= 0.05,
        "angle_test": angle,
        "verdict": {
            "scored": a["scored"],
            "reproduced": reproduced,
            "casa_agrees": casa_agrees,
            "h_rm": hrm,
        },
    }


def main(argv):
    root, out = Path(argv[0]), Path(argv[1])
    res = [score_block(root, out, b) for b in BLOCKS]
    (out / "score.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    # the arms' records without binned spectra (lower_band_bins, re_im_s_5mhz)
    arms = {}
    for b in BLOCKS:
        rec = json.loads((out / f"{b}.json").read_text(encoding="utf-8"))
        for f in rec["chi_fit"].values():
            f.pop("lower_band_bins", None)
        rec["transition"].pop("re_im_s_5mhz", None)
        arms[b] = rec
    (out / "arms.json").write_text(json.dumps(arms, indent=1), encoding="utf-8")
    for r in res:
        print(r["block"], json.dumps(r["verdict"]), "model", r["model_max_rel_diff_casa_vs_rang_per_corr"])


if __name__ == "__main__":
    main(sys.argv[1:])
