# SPDX-License-Identifier: MIT
"""cal-avg-flag, the frozen measurement (research/cal-avg-flag.md sections 4-6)
on one held-out scan:

    python measure.py SET SCAN OUT.json [--no-inject] [--solve]

SET: eso (ESO 137 ms1_primary, L firstpass + known RFI), e2n (E2-N, the same),
d (UHF gate D, UHF firstpass, fraction and survival only).
Arms: N (native, reference), T (8x averaged, today: the showcase's width
scaling Ws on L sets, the strategy as it is on D), M (strategy as it is plus
`flag.calibrator_model: smooth`, 16 MHz), WM (Ws plus the model; L sets).
The model is the code under test: `rang.core_flag.subtract_calibrator_model`.
"""

import sys
import time

import calflag as cf
import diag
import inject as inj
import numpy as np
from rang import cal_gain, core_flag

K = 8
MODEL_MHZ = 16.0
CONVENTIONS = ("indep", "f1")  # the first is the gated one


def load(set_, scan):
    if set_ == "eso":
        s = cf.load_eso(scan, 1, known_rfi=False, keep_weights=True)
    else:
        s = cf.load_scan(scan, ms=cf.SETS[set_][0], with_flag_d=False)
        s["received"] = s["flag"].copy()
    if set_ != "d":
        s["flag"] = cf.known_rfi(s, s["received"].copy())
    return s


def arms(set_):
    base = cf.strategy(cf.SETS[set_][1])
    if set_ == "d":
        return {"T": (base, False), "M": (base, True)}
    ws = diag.edit_widths_showcase(base)
    return {"T": (ws, False), "M": (base, True), "WM": (ws, True)}


def run(scan, steps, model, data=None):
    d = scan["data"] if data is None else data
    if model:
        d = core_flag.subtract_calibrator_model(
            d, scan["flag"], scan["a1"], scan["a2"], scan["width"], MODEL_MHZ
        )
    return cf.tricolour(scan, steps, data=d)["flags"]


def survival(flags, scan):
    s = cf.survival(flags, scan)
    s.pop("per_interval")
    return s


def eligible(native):
    return (~native["flag"].any(axis=2)) & cf.cross(native)[:, None]


def chance(flags_native, elig):
    return float((flags_native[..., 0] & elig).sum() / max(1, elig.sum()))


def solve_count(flags, scan):
    """Antennas keeping a solution: `cal_gain.solve`, calmode ap, 60 s,
    minblperant 4, CASA rules, unit model (section 6.4)."""
    a1, a2 = scan["a1"], scan["a2"]
    nant = len(scan["pos"])
    zeros = np.zeros(len(a1), int)
    tb, keys = cal_gain.solint_bins(scan["time"], zeros, zeros, "60s")
    data = scan["data"]
    model = np.ones_like(data)
    model[..., 1:3] = 0
    weights = np.ones(data.shape, np.float32)
    # reference antennas: most unflagged cells under these flags first
    good = np.zeros(nant)
    np.add.at(good, a1, (~flags[..., 0]).sum(axis=1))
    np.add.at(good, a2, (~flags[..., 0]).sum(axis=1))
    refants = [int(a) for a in np.argsort(-good)[:5]]
    sol = cal_gain.solve(
        data, model, weights, flags, np.zeros(len(a1), bool), a1, a2, tb,
        nant=nant, calmode="ap", refant=refants, positions=scan["pos"],
        minblperant=4,
    )  # fmt: skip
    ok = ~sol.flags.all(axis=(1, 3))  # (time, antenna): some hand, some bin
    present = np.zeros(nant, bool)
    present[a1[a1 != a2]] = True
    present[a2[a1 != a2]] = True
    return {
        "intervals": len(keys),
        "antennas": int(present.sum()),
        "solved_every_interval": int((ok.all(axis=0) & present).sum()),
        "solved_some_interval": int((ok.any(axis=0) & present).sum()),
        "lost_antenna_intervals": int((~ok & present[None]).sum()),
    }


def main(set_, scan_no, path, do_inject=True, do_solve=False):
    t00 = time.perf_counter()
    res = {"set": set_, "scan": int(scan_no), "k": K, "model_mhz": MODEL_MHZ}
    native = load(set_, scan_no)
    nchan = native["data"].shape[1]
    base = cf.strategy(cf.SETS[set_][1])
    arm_steps = arms(set_)
    elig = eligible(native)
    res["rows"] = len(native["a1"])
    res["input_native"] = cf.fraction(native["flag"], native)

    def averaged(data=None):
        return cf.average_w(native, K, data=data, known=set_ != "d")

    t0 = time.perf_counter()
    fn = run(native, base, False)
    res["N"] = {
        "seconds": round(time.perf_counter() - t0, 1),
        "fraction": cf.fraction(fn, native),
        "survival": survival(fn, native),
        "chance": chance(fn, elig),
    }
    a8 = averaged()
    res["input_a8"] = cf.fraction(a8["flag"], a8)
    n8 = nchan // K
    fn8 = fn[:, : n8 * K].reshape(len(fn), n8, K, -1).all(axis=2)
    res["N"]["fraction_on_a8_grid"] = cf.fraction(fn8, a8)
    del fn, fn8
    print("N", res["N"]["fraction"], res["N"]["survival"], flush=True)
    clean = {}
    for name, (steps, model) in arm_steps.items():
        t0 = time.perf_counter()
        fl = run(a8, steps, model)
        clean[name] = fl
        res[name] = {
            "seconds": round(time.perf_counter() - t0, 1),
            "fraction": cf.fraction(fl, a8),
            "survival": survival(fl, a8),
            "chance": chance(cf.expand(fl, K, nchan), elig),
        }
        print(name, res[name]["fraction"], res[name]["survival"], flush=True)
    if do_solve:
        for name in ("T", "WM" if "WM" in clean else "M"):
            t0 = time.perf_counter()
            res[name]["solve"] = solve_count(clean[name], a8)
            res[name]["solve"]["seconds"] = round(time.perf_counter() - t0, 1)
            print(name, "solve", res[name]["solve"], flush=True)
    del clean, a8
    if do_inject:
        for conv in CONVENTIONS:
            per = {n: [] for n in ("N", *arm_steps)}
            for seed in inj.SEEDS:
                data, masks, _ = inj.inject(native, seed, convention=conv)
                per["N"].append(inj.recall(run(native, base, False, data=data), masks))
                a8i = averaged(data)
                del data
                for name, (steps, model) in arm_steps.items():
                    fl = cf.expand(run(a8i, steps, model), K, nchan)
                    per[name].append(inj.recall(fl, masks))
                del a8i, masks
                got = {n: p[-1]["pooled"]["recall"] for n, p in per.items()}
                print(conv, seed, got, flush=True)
            for name, p in per.items():
                rec = {}
                for m in (*inj.MORPHOLOGIES, "pooled"):
                    cells = sum(x[m]["cells"] for x in p)
                    hit = sum(x[m]["flagged"] for x in p)
                    rec[m] = {
                        "cells": cells,
                        "flagged": hit,
                        "recall": hit / max(1, cells),
                    }
                res[name].setdefault("recall", {})[conv] = rec
    res["seconds"] = round(time.perf_counter() - t00, 1)
    cf.dump(res, path)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    main(*args, do_inject="--no-inject" not in sys.argv, do_solve="--solve" in sys.argv)
