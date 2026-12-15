"""#533 cut of the least-squares phase step (research/sp-phase-from-ap-533.md section 7): as
section 3's cut, on fresh seeds 536-538, arms D (Sp as now) and L (Sp `phase_solver:
least_squares`); two noiseless cases (seed 536, +-30 and +-180 deg) where the arms must agree.

    python sim533ls.py OUT SEED    # one seed (6 cases, 12 solves): OUT/ls-SEED.json
    python sim533ls.py OUT score   # the frozen rule: OUT/score-ls.json

Rang venv, repository root's `python` on PYTHONPATH; c5pa.ms is built by
examples/c5_selfcal_sim.py when OUT has none.
"""

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from rang import cal_selfcal, core_ms
from rang import core_ms_write as tables

ROOT = Path(__file__).resolve().parents[3]
SEEDS = (536, 537, 538)
# Amendment 1 (note section 9): new seeds; noiseless gains constant over the interval.
AMENDED = (539, 540, 541)
# Amendment 2 (note section 12): the option halves every other update; new seeds.
AMENDED2 = (542, 543, 544)
FIELD = 3
SPREADS = (30, 90, 180)
S1 = (2.0, 10.0)
DELTA_DEG = 0.5
ARMS = {"D": {}, "L": {"phase_solver": "least_squares"}}
NOISELESS = (30, 180)  # seed 536 only


def columns(ms, names):
    with core_ms.open_table(ms) as t:
        return {n: np.asarray(t.getcol(n)) for n in names}


def unit_power(model, flag, a1, a2, tindex, nant):
    """Section 2's p for unit weights: the median over antennas and hands of the median over
    integrations of sum |M|^2 over the antenna's cross baselines and every channel."""
    nint = int(tindex.max()) + 1
    power = np.zeros((nint, nant, 2))
    cross = a1 != a2
    for h, c in enumerate((0, model.shape[-1] - 1)):
        cell = np.where(flag[..., c], 0.0, np.abs(model[..., c]) ** 2).sum(axis=1)
        cell = np.where(cross, cell, 0.0)
        np.add.at(power[:, :, h], (tindex, a1), cell)
        np.add.at(power[:, :, h], (tindex, a2), cell)
    per = np.median(power, axis=0)
    return float(np.median(per[per > 0]))


def truth_gains(rng, nint, nant, delta_deg):
    d = np.radians(delta_deg)
    phase = rng.uniform(-np.pi, np.pi, (1, nant, 2)) + np.cumsum(
        np.concatenate([np.zeros((1, nant, 2)), rng.normal(0, d, (nint - 1, nant, 2))]),
        axis=0,
    )
    logamp = np.cumsum(
        np.concatenate(
            [np.zeros((1, nant, 2)), rng.normal(0, d / 10, (nint - 1, nant, 2))]
        ),
        axis=0,
    )
    return np.exp(logamp + 1j * phase)


def corrupt(model, g, a1, a2, tindex, sigma, rng):
    gp, gq = g[tindex, a1], g[tindex, a2]  # (row, 2)
    if model.shape[-1] != 4:
        raise ValueError("four correlations expected")
    data = np.empty_like(model)
    for c, (i, j) in enumerate(((0, 0), (0, 1), (1, 0), (1, 1))):
        data[..., c] = gp[:, None, i] * model[..., c] * np.conj(gq[:, None, j])
    noise = (
        rng.standard_normal(model.shape) + 1j * rng.standard_normal(model.shape)
    ) * (sigma / np.sqrt(2))
    return (data + noise).astype(np.complex64)


def score(sol, row_tindex, g_true, kind):
    """Per integration, the gauge-free products of the solved gains of its bin against the
    true gains of that integration: the p95 of the phase error (deg) and of |ratio| - 1."""
    nint = g_true.shape[0]
    bin_of = np.full(nint, -1)
    bin_of[row_tindex] = sol.time_bin
    gs = sol.gains[bin_of][:, 0]  # (int, ant, 2), freq bin 0
    fs = sol.flags[bin_of][:, 0]
    nant = g_true.shape[1]
    p, q = np.triu_indices(nant, 1)
    ps = gs[:, p] * np.conj(gs[:, q])
    pt = g_true[:, p] * np.conj(g_true[:, q])
    ok = ~fs[:, p] & ~fs[:, q]
    ratio = (ps / pt)[ok]
    phase = np.degrees(np.abs(np.angle(ratio)))
    amp = np.abs(np.abs(ratio) - 1)
    return {
        "phase_p95_deg": float(np.percentile(phase, 95)),
        "amp_p95": float(np.percentile(amp, 95)),
        "phase_median_deg": float(np.median(phase)),
        "amp_median": float(np.median(amp)),
        "products": int(ok.sum()),
        "time_bins": int(sol.gains.shape[0]),
    }


def spread_start(g, spread):
    """The first integration's phase of each antenna and hand scaled from +-180 to +-spread
    degrees; the random walk after it kept."""
    first = np.angle(g[:1])
    return np.abs(g) * np.exp(1j * (np.angle(g) - first + first * spread / 180))


def run(out, seed):
    src = out / "c5pa.ms"
    if not src.exists():
        subprocess.run(
            [
                sys.executable,
                str(ROOT / "examples" / "c5_selfcal_sim.py"),
                "c5pa",
                str(out),
            ],
            check=True,
        )
    work = out / f"work-{seed}.ms"
    if work.exists():
        shutil.rmtree(work)
    shutil.copytree(src, work)
    c = columns(
        work, ["FIELD_ID", "TIME", "ANTENNA1", "ANTENNA2", "MODEL_TRUE", "FLAG"]
    )
    with core_ms.open_table(work / "ANTENNA") as t:
        nant = len(t.getcol("NAME"))
    rows = np.flatnonzero(c["FIELD_ID"] == FIELD)
    model = c["MODEL_TRUE"][rows]
    flag = np.asarray(c["FLAG"][rows], bool)
    a1, a2 = c["ANTENNA1"][rows], c["ANTENNA2"][rows]
    times, tindex = np.unique(c["TIME"][rows], return_inverse=True)
    tindex = tindex.reshape(-1)
    p1 = unit_power(model, flag, a1, a2, tindex, nant)
    cases = []
    plan = [(sp, s1) for sp in SPREADS for s1 in S1]
    if seed in (SEEDS[0], AMENDED[0], AMENDED2[0]):
        plan += [(sp, np.inf) for sp in NOISELESS]
    for spread, s1 in plan:
        rng = np.random.default_rng([seed, spread, 0 if np.isinf(s1) else int(s1 * 10)])
        walk = 0.0 if (seed in AMENDED + AMENDED2 and np.isinf(s1)) else DELTA_DEG
        g = spread_start(truth_gains(rng, len(times), nant, walk), spread)
        sigma = np.sqrt(p1) / s1  # 0 when noiseless
        data = corrupt(model, g, a1, a2, tindex, sigma, rng)
        full = np.asarray(columns(work, ["DATA"])["DATA"])
        full[rows] = data
        wsp = np.zeros(full.shape, np.float32)
        wsp[rows] = 1.0 if sigma == 0 else 1.0 / sigma**2
        with tables.open_table(work, readonly=False) as t:
            t.putcol("DATA", full)
            t.putcol("WEIGHT_SPECTRUM", wsp)
        case = {"seed": seed, "spread_deg": spread,
                "s1": None if np.isinf(s1) else s1, "sigma": float(sigma),
                "arms": {}}  # fmt: skip
        sols = {}
        for arm, extra in ARMS.items():
            started = time.perf_counter()
            sol = cal_selfcal.solve(
                work, {"type": "Sp", "name": "Sp", "solint": "inf", **extra}, rows=rows,
                field_id=FIELD, input_column="DATA", model_column="MODEL_TRUE",
                weight_column="WEIGHT_SPECTRUM", refant=0, gain_clip=(0.5, 2.0),
            )  # fmt: skip
            s = score(sol, tindex, g, "Sp")
            s["seconds"] = time.perf_counter() - started
            s["iterations"] = int(sol.iterations)
            s["converged_fraction"] = float(sol.converged_fraction)
            case["arms"][arm] = s
            sols[arm] = sol
        p, q = np.triu_indices(nant, 1)
        pd, pl = (
            sols[a].gains[..., p, :] * np.conj(sols[a].gains[..., q, :]) for a in ARMS
        )
        pt = g[0, p] * np.conj(g[0, q])  # (pair, hand): constant gains (amendment 1)
        case["max_truth_difference_deg"] = {
            a: float(
                np.degrees(
                    np.abs(
                        np.angle(
                            sols[a].gains[:, 0, p]
                            * np.conj(sols[a].gains[:, 0, q])
                            / pt
                        )
                    )
                ).max()
            )
            for a in ARMS
        }
        case["max_product_difference_deg"] = float(
            np.degrees(np.abs(np.angle(pd / pl))).max()
        )
        cases.append(case)
        print(seed, spread, s1, {a: (round(v["phase_median_deg"], 2),
              round(v["phase_p95_deg"], 2), v["iterations"]) for a, v in
              case["arms"].items()}, flush=True)  # fmt: skip
    shutil.rmtree(work)
    with open(out / f"ls-{seed}.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump({"seed": seed, "p1_unit": p1, "cases": cases}, f, indent=1)
        f.write("\n")


def rule(out, seeds=SEEDS):
    amended = seeds != SEEDS
    cases = []
    for seed in seeds:
        cases += json.loads((out / f"ls-{seed}.json").read_text(encoding="utf-8"))[
            "cases"
        ]
    noisy = [c for c in cases if c["s1"] is not None]
    clean = [c for c in cases if c["s1"] is None]
    ratios = [
        c["arms"]["L"]["phase_p95_deg"] / c["arms"]["D"]["phase_p95_deg"] for c in noisy
    ]
    it_l = float(np.median([c["arms"]["L"]["iterations"] for c in noisy]))
    it_d = float(np.median([c["arms"]["D"]["iterations"] for c in noisy]))
    same = max(c["max_product_difference_deg"] for c in clean)
    if amended:
        same = max(
            same, *(v for c in clean for v in c["max_truth_difference_deg"].values())
        )
    if max(ratios) > 1.10 or same > 1e-3:
        verdict = "fail"
    elif max(ratios) <= 1.05 and min(ratios) <= 0.90 and it_l <= it_d:
        verdict = "pass"
    else:
        verdict = "no difference that matters"
    rows = [
        {"seed": c["seed"], "spread_deg": c["spread_deg"], "s1": c["s1"],
         **{f"{a}_{k}": c["arms"][a][f"phase_{k}_deg"] for a in ARMS for k in ("median", "p95")},
         **{f"{a}_iterations": c["arms"][a]["iterations"] for a in ARMS},
         **{f"{a}_converged": c["arms"][a]["converged_fraction"] for a in ARMS},
         "max_product_difference_deg": c["max_product_difference_deg"]}
        for c in cases
    ]  # fmt: skip
    with open(
        out
        / {SEEDS: "score-ls.json", AMENDED: "score-ls-amended.json"}.get(
            seeds, "score-ls-amended2.json"
        ),
        "w",
        encoding="utf-8",
        newline="\n",
    ) as f:
        json.dump(
            {"note": "research/sp-phase-from-ap-533.md section 7", "rows": rows,
             "worst_ratio": max(ratios), "best_ratio": min(ratios),
             "median_iterations": {"D": it_d, "L": it_l},
             "noiseless_max_difference_deg": same, "verdict": verdict}, f, indent=1,
        )  # fmt: skip
        f.write("\n")
    for r in rows:
        print(r)
    print("worst", round(max(ratios), 3), "best", round(min(ratios), 3), "iterations D", it_d,
          "L", it_l, "noiseless", same, verdict)  # fmt: skip


def main(out, what):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    if what == "score":
        rule(out)
    elif what == "score-amended":
        rule(out, AMENDED)
    elif what == "score-amended2":
        rule(out, AMENDED2)
    else:
        run(out, int(what))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
