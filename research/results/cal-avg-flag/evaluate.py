# SPDX-License-Identifier: MIT
"""cal-avg-flag: the frozen decision rule (research/cal-avg-flag.md section 7)
applied to measure/<set>-<scan>.json.

    python evaluate.py MEASURE_DIR OUT.json

On D (UHF strategy, no width-scaled file) T is the unscaled strategy, so WM
there is T plus the model, i.e. the M arm; it is judged as such.
Recall minus chance is pooled over scans by summing injected and flagged
cells; chance is pooled weighted by each scan's injected cells.
"""

import json
import sys
from pathlib import Path

L_SCANS = [("eso", 11), ("e2n", 1), ("e2n", 2), ("e2n", 3), ("e2n", 4)]
D_SCANS = [("d", 2), ("d", 3), ("d", 5), ("d", 10)]
MORPH = ("narrowband", "time-burst", "antenna-local", "single-baseline")


def arm(res, name):
    if name == "WM" and "WM" not in res:
        return res["M"]
    return res[name]


def fails(a):
    return a["survival"]["fail_any_interval"]


def pooled(results, name, conv, m):
    cells = hit = ch = 0.0
    for r in results:
        a = arm(r, name)
        x = a["recall"][conv][m]
        cells += x["cells"]
        hit += x["flagged"]
        ch += a["chance"] * x["cells"]
    rec = hit / max(1, cells)
    chance = ch / max(1, cells)
    return {"recall": rec, "chance": chance, "excess": rec - chance}


def judge(cand, meas):
    L = [meas[k] for k in L_SCANS]
    D = [meas[k] for k in D_SCANS]
    out = {"candidate": cand, "a": {}, "b": {}, "c": {}}
    ok_a = True
    for r in L + D:
        key = f"{r['set']}-{r['scan']}"
        c, n, t = fails(arm(r, cand)), fails(r["N"]), fails(r["T"])
        ok = c <= n and c <= t
        out["a"][key] = {"fails": [n, t, c], "pass": ok}
        ok_a &= ok
    eso = meas[("eso", 11)]
    if "solve" in eso["T"] and "solve" in arm(eso, cand):
        st = eso["T"]["solve"]["solved_every_interval"]
        sc = arm(eso, cand)["solve"]["solved_every_interval"]
        out["a"]["solve_eso11"] = {"T": st, cand: sc, "pass": sc >= st}
        ok_a &= sc >= st
    else:
        out["a"]["solve_eso11"] = "not measured for this arm"
    out["a"]["pass"] = ok_a
    out["a"]["T_loses_antennas_on_eso11"] = fails(eso["T"]) > 0 or (
        eso["T"].get("solve", {}).get("solved_every_interval", 0)
        < eso["T"].get("solve", {}).get("antennas", 0)
    )
    ok_b = True
    for r in L:
        key = f"{r['set']}-{r['scan']}"
        n, t, c = r["N"]["fraction"], r["T"]["fraction"], arm(r, cand)["fraction"]
        bound = max(n + 0.05, t - 0.5 * (t - n))
        out["b"][key] = {
            "N": n,
            "N_a8_grid": r["N"].get("fraction_on_a8_grid"),
            "T": t,
            cand: c,
            "bound": bound,
            "pass": c <= bound,
        }
        ok_b &= c <= bound
    for r in D:
        key = f"{r['set']}-{r['scan']}"
        n, t, c = r["N"]["fraction"], r["T"]["fraction"], arm(r, cand)["fraction"]
        bound = max(n, t) + 0.05
        out["b"][key] = {"N": n, "T": t, cand: c, "bound": bound, "pass": c <= bound}
        ok_b &= c <= bound
    out["b"]["pass"] = ok_b
    ok_c = True
    for conv in ("indep", "f1"):
        per = {}
        for m in (*MORPH, "pooled"):
            nn = pooled(L, "N", conv, m)
            cc = pooled(L, cand, conv, m)
            tt = pooled(L, "T", conv, m)
            margin = 0.05 if m == "pooled" else 0.10
            ok = cc["excess"] >= nn["excess"] - margin
            per[m] = {"N": nn, "T": tt, cand: cc, "margin": margin, "pass": ok}
            if conv == "indep":
                ok_c &= ok
        out["c"][conv] = per
    out["c"]["pass (gated convention indep)"] = ok_c
    out["pass"] = ok_a and ok_b and ok_c
    return out


def main(d, path):
    meas = {}
    for k in L_SCANS + D_SCANS:
        meas[k] = json.loads((Path(d) / f"{k[0]}-{k[1]}.json").read_text())
    res = {"WM": judge("WM", meas), "M": judge("M", meas)}
    wm, m = res["WM"], res["M"]
    if wm["pass"]:
        res["outcome"] = "WM passes"
    elif m["pass"]:
        res["outcome"] = "WM fails, M passes"
    elif all(x["a"]["pass"] and x["b"]["pass"] for x in (wm, m)):
        res["outcome"] = "partial: both fail on (c) only"
    elif all(not (x["a"]["pass"] and x["b"]["pass"]) for x in (wm, m)):
        res["outcome"] = "null: both fail (a) or (b)"
    else:
        # not named in section 7: one arm fails (c) only, the other (a) or (b)
        res["outcome"] = "no pass; combination not named in section 7: " + ", ".join(
            f"{n} fails "
            + ("(c) only" if x["a"]["pass"] and x["b"]["pass"] else "(a) or (b)")
            for n, x in (("WM", wm), ("M", m))
        )
    Path(path).write_text(json.dumps(res, indent=1))
    for c in ("WM", "M"):
        r = res[c]
        print(
            c,
            "a",
            r["a"]["pass"],
            "b",
            r["b"]["pass"],
            "c",
            r["c"]["pass (gated convention indep)"],
        )
    print(res["outcome"])


if __name__ == "__main__":
    main(*sys.argv[1:])
