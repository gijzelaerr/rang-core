# SPDX-License-Identifier: MIT
"""caracal-compare-430: per-row tolerances and the reading (research/caracal-compare-430.md 5, 9 D3).

    python bounds.py freeze KQ_POST_DIR OUT.json [--floor FLOOR.json]
    python bounds.py read BOUNDS.json R_POST_DIR COMPARATOR OUT.json
    python bounds.py report BOUNDS.json DIR ARM COMPARATOR OUT.json   # reported, never gated

`freeze` runs after K and Q, before anything of R exists: it reads the K-Q pair's
scorer outputs (measures()), and each bound is that row's K-Q difference, never less
than the floor (R0's re-measured floor; the defaults below are cubical-oracle.md 3.3's,
to be replaced by R0's own K-Q reading). `read` takes R against one comparator (K or Q)
and says, per measure, whether |R/comparator - 1| (or, for the image difference, the
rms over the comparator's residual rms) is within the bound. Comparable means every
measure within. Measures:

- q1_f: Q1 F ratio (held-out rms, score.py rms on the F image)
- q2: Q2 ratio (score.py final, q2_ratio)
- flux_m1: flux.py pair, M1_median_ratio
- flux_bdsf: flux.py bdsf-ratio, median_ratio
- imgdiff: imgdiff.py, diff_rms_over_resid_b (a level, not a ratio)
"""

import json
import sys
from pathlib import Path

FLOOR = {
    "q1_f": 0.001,
    "q2": 0.015,
    "flux_m1": 0.002,
    "flux_bdsf": 0.002,
    "imgdiff": 0.10,
}
LEVELS = ("imgdiff",)
# Amendment 2 (2026-12-14, post hoc, after the S0 smoke): CARACal's WSClean 3.6 puts about
# 1.15-1.25x the model flux of WSClean 3.7 into the same restored image, so model flux (M1)
# against K measures the imager version, not the calibration. M1 is reported against K and
# gated against Q only, and its bound is the floor, never the K-Q difference.
NOT_GATED = {"K": ("flux_m1",)}
FLOOR_ONLY = ("flux_m1",)


def _dev(name, v):
    return abs(v) if name in LEVELS else abs(v - 1.0)


def freeze_from(kq, floor):
    return {
        m: floor[m] if m in FLOOR_ONLY else max(_dev(m, kq[m]), floor[m]) for m in floor
    }


def read_against(r, bounds, comp=None):
    skip = NOT_GATED.get(comp, ())
    rows = {m: {"value": r[m], "deviation": _dev(m, r[m]), "bound": b,
                "within": _dev(m, r[m]) <= b, "gated": m not in skip}
            for m, b in bounds.items()}  # fmt: skip
    missed = [m for m, v in rows.items() if v["gated"] and not v["within"]]
    return {"measures": rows, "missed": missed, "comparable": not missed}


def measures(post, a, b):
    """The five measures of the pair a-b from post.sh's files in POST."""
    p = Path(post)
    j = lambda name: json.loads((p / name).read_text())
    q1a, q1b = j(f"F-{a}.json"), j(f"F-{b}.json")
    return {
        "q1_f": q1a["robust"] / q1b["robust"],
        "q2": j(f"final-{a}-{b}.json")["q2_ratio"],
        "flux_m1": j(f"flux-{a}-{b}.json")["M1_median_ratio"],
        "flux_bdsf": j(f"bdsf-{a}-{b}.json")["median_ratio"],
        "imgdiff": j(f"diff-{a}-{b}.json")["diff_rms_over_resid_b"],
    }


def freeze(post, out, *opts):
    floor = FLOOR
    if "--floor" in opts:  # R0's frozen bounds.json, or a plain {measure: value}
        f = json.loads(Path(opts[opts.index("--floor") + 1]).read_text())
        floor = f.get("bounds", f)
    kq = measures(post, "Q", "K")
    res = {"kq": kq, "floor": floor, "bounds": freeze_from(kq, floor)}
    Path(out).write_text(json.dumps(res, indent=1))
    print(json.dumps(res))


def read(bounds, post, comp, out):
    b = json.loads(Path(bounds).read_text())["bounds"]
    res = read_against(measures(post, "R", comp), b, comp)
    res["comparator"] = comp
    Path(out).write_text(json.dumps(res, indent=1))
    print(json.dumps(res))


def report(bounds, post, a, comp, out):
    """Amendment 7: a diagnostic image (ARM) against COMPARATOR, the image measures only
    (q1_f is left out when DIR has no F-ARM.json). Reported, not gated."""
    b = json.loads(Path(bounds).read_text())["bounds"]
    p = Path(post)
    j = lambda name: json.loads((p / name).read_text())
    m = {
        "q2": j(f"final-{a}-{comp}.json")["q2_ratio"],
        "flux_m1": j(f"flux-{a}-{comp}.json")["M1_median_ratio"],
        "flux_bdsf": j(f"bdsf-{a}-{comp}.json")["median_ratio"],
        "imgdiff": j(f"diff-{a}-{comp}.json")["diff_rms_over_resid_b"],
    }
    res = read_against(m, {k: b[k] for k in m}, comp)
    res.update({"arm": a, "comparator": comp, "gated": False})
    Path(out).write_text(json.dumps(res, indent=1))
    print(json.dumps(res))


if __name__ == "__main__":
    verb, *args = sys.argv[1:]
    {"freeze": freeze, "read": read, "report": report}[verb](*args)
