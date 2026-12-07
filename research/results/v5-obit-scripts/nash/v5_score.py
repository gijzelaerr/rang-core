# SPDX-License-Identifier: MIT
"""v5_score.py: section 6 verdicts and section 4.5 time and memory ratios from V5's runs.

    v5_score.py OUT_DIR > v5-obit.json

Reads OUT_DIR/runs/<ARM>-<DS>-j<J>-r1/measures.json (v5_measure.py) and every run's
timing.json. Tolerances as frozen in research/v5-obit.md section 6.
"""

from __future__ import annotations

import json
import statistics as st
import sys
from pathlib import Path

PAIRS = [("O", "W"), ("O", "G"), ("G", "W")]
ALPHA_P_MIN_JY = 0.05  # pilot: alpha tolerance only for sources >= 50 mJy


def med(x):
    return float(st.median(x)) if x else None


def load(out: Path, arm: str, ds: str, j: int = 16):
    for jj in (j, 1):
        f = out / "runs" / f"{arm}-{ds}-j{jj}-r1" / "measures.json"
        if f.exists():
            return json.loads(f.read_text())
    return None


def bpa_diff(a, b):
    d = abs(a - b) % 180.0
    return min(d, 180.0 - d)


def score_ds(out: Path, ds: str) -> dict:
    m = {a: load(out, a, ds) for a in "GWO"}
    res = {
        "runs": {a: (v["run"] if v else None) for a, v in m.items()},
        "pairs": {},
        "verdicts": [],
    }
    if not all(m.values()):
        res["missing"] = [a for a, v in m.items() if not v]
    for a, b in PAIRS:
        if not (m[a] and m[b]):
            continue
        sa, sb = m[a]["sources"], m[b]["sources"]
        ds_ = [abs(x["s_nu0_jy"] / y["s_nu0_jy"] - 1) for x, y in zip(sa, sb)]
        da = [abs(x["alpha"] - y["alpha"]) for x, y in zip(sa, sb)]
        if ds == "P":
            strong = [
                abs(x["alpha"] - y["alpha"])
                for x, y in zip(sa, sb)
                if x["wsclean_aperture_jy"] >= ALPHA_P_MIN_JY
            ]
            a_ok = bool(strong) and max(strong) <= 0.1
        else:
            strong = None
            a_ok = med(da) <= 0.03 and max(da) <= 0.1
        mfs = {
            k: next(p for p in m[k]["planes"] if p["label"] == "MFS") for k in (a, b)
        }
        sub = {
            k: med(
                [p["noise"]["mad_jy"] for p in m[k]["planes"] if p["label"] != "MFS"]
            )
            for k in (a, b)
        }
        ratio = mfs[a]["noise"]["mad_jy"] / mfs[b]["noise"]["mad_jy"]
        p = {
            "flux_abs_rel_median": med(ds_),
            "flux_abs_rel_largest": max(ds_),
            "flux_agree": med(ds_) <= 0.01 and max(ds_) <= 0.03,
            "alpha_abs_diff_median": med(da),
            "alpha_abs_diff_largest": max(da),
            "alpha_abs_diff_ge50mJy": strong,
            "alpha_agree": a_ok,
            "rms_mad_ratio": ratio,
            "rms_std_ratio": mfs[a]["noise"]["std_jy"] / mfs[b]["noise"]["std_jy"],
            "rms_subband_median_ratio": sub[a] / sub[b],
            "rms_agree": 0.9 <= ratio <= 1.1,
        }
        res["pairs"][f"{a}-{b}"] = p
    for k, v in m.items():
        if not v:
            continue
        mfs = next(p for p in v["planes"] if p["label"] == "MFS")
        e = {
            "bmaj": mfs["bmaj_arcsec"],
            "bmin": mfs["bmin_arcsec"],
            "bpa": mfs["bpa_deg"],
            "rms_mad_jy": mfs["noise"]["mad_jy"],
            "rms_std_jy": mfs["noise"]["std_jy"],
        }
        if ds == "S1":
            fl = [abs(s["s_nu0_jy"] / s["truth_jy"] - 1) for s in v["sources"]]
            al = [abs(s["alpha"]) for s in v["sources"]]
            e |= {"truth_flux_median": med(fl), "truth_flux_largest": max(fl), "truth_flux_agree": med(fl) <= 0.01,
                  "truth_alpha_median": med(al), "truth_alpha_largest": max(al), "truth_alpha_agree": med(al) <= 0.03}  # fmt: skip
        if "obit_alpha_plane" in v["sources"][0]:
            e["obit_alpha_plane"] = [s["obit_alpha_plane"] for s in v["sources"]]
        res[k] = e
    if m["W"]:
        wb = res["W"]
        for k in ("G", "O"):
            if m[k]:
                b = res[k]
                res[k]["beam_vs_W"] = {
                    "bmaj_rel": b["bmaj"] / wb["bmaj"] - 1,
                    "bmin_rel": b["bmin"] / wb["bmin"] - 1,
                    "bpa_diff_deg": bpa_diff(b["bpa"], wb["bpa"]),
                    "agree": abs(b["bmaj"] / wb["bmaj"] - 1) <= 0.05 and abs(b["bmin"] / wb["bmin"] - 1) <= 0.05 and bpa_diff(b["bpa"], wb["bpa"]) <= 5.0,
                }  # fmt: skip
    return res


def timings(out: Path) -> dict:
    rows = {}
    for f in sorted(out.glob("runs/*/timing.json")):
        t = json.loads(f.read_text())
        if t.get("tag"):
            continue
        key = f"{t['arm']}-{t['ds']}-j{t['j']}"
        rows.setdefault(key, []).append(
            {
                k: t.get(k)
                for k in (
                    "rep",
                    "rc",
                    "wall_s",
                    "user_s",
                    "sys_s",
                    "maxrss_gb",
                    "cpu_per_wall",
                )
            }
        )
    summ = {}
    for key, rr in rows.items():
        ok = [r for r in rr if r["rc"] == 0 and r["wall_s"]]
        w = [r["wall_s"] for r in ok]
        summ[key] = {"n": len(ok), "wall_median_s": med(w), "wall_min_s": min(w) if w else None, "wall_max_s": max(w) if w else None,
                     "cpu_median_s": med([r["user_s"] + r["sys_s"] for r in ok]), "maxrss_gb_max": max([r["maxrss_gb"] for r in ok], default=None),
                     "runs": rr}  # fmt: skip
    ratios = {}
    for ds in ("S1", "P"):
        for j in (16, 1):
            g, w, o = (summ.get(f"{a}-{ds}-j{j}") for a in "GWO")
            for name, a, b in (("O/W", o, w), ("O/G", o, g), ("W/G", w, g)):
                if a and b and a["wall_median_s"] and b["wall_median_s"]:
                    ratios[f"{ds}-j{j} {name}"] = {
                        "wall": a["wall_median_s"] / b["wall_median_s"],
                        "cpu": a["cpu_median_s"] / b["cpu_median_s"],
                        "maxrss": a["maxrss_gb_max"] / b["maxrss_gb_max"],
                    }
    return {"per_arm": summ, "ratios": ratios}


def main() -> None:
    out = Path(sys.argv[1])
    rec = {"S1": score_ds(out, "S1"), "P": score_ds(out, "P"), "timing": timings(out)}
    print(json.dumps(rec, indent=1))


if __name__ == "__main__":
    main()
