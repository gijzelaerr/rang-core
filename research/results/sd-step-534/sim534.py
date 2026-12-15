"""#534 cut (research/sd-step-534.md section 4): C5's c5pa MS, field 3, gains
exp(i(phi0 + w(t) + 2 pi tau (nu - nu0))) with tau = +-U(0.05, 0.4) ns per antenna and hand,
phi0 spread over +-30, 90 and 180 degrees, a 0.5 degree per-integration walk, s1 2 and 10,
seeds 545-547, solint inf; arms D (Sd as now) and L (Sd `solver_step: least_squares`); two
noiseless cases (seed 545, +-30 and +-180 deg) with constant gains.

    python sim534.py OUT SEED    # one seed (6 or 8 cases): OUT/sd-SEED.json
    python sim534.py OUT score   # the frozen rule: OUT/score.json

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
SEEDS = (545, 546, 547)
FIELD = 3
SPREADS = (30, 90, 180)
S1 = (2.0, 10.0)
DELTA_DEG = 0.5
TAU_NS = (0.05, 0.4)
ARMS = {"D": {}, "L": {"solver_step": "least_squares"}}
NOISELESS = (30, 180)  # seed 545 only


def columns(ms, names):
    with core_ms.open_table(ms) as t:
        return {n: np.asarray(t.getcol(n)) for n in names}


def unit_power(model, flag, a1, a2, tindex, nant):
    """#121's p for unit weights: the median over antennas and hands of the median over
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


def truth(rng, nint, nant, freq, spread, walk_deg):
    """Gains (int, chan, ant, hand) and the delays (ant, hand) in ns."""
    phi0 = rng.uniform(-1, 1, (1, nant, 2)) * np.radians(spread)
    walk = np.cumsum(
        np.concatenate(
            [
                np.zeros((1, nant, 2)),
                rng.normal(0, np.radians(walk_deg), (nint - 1, nant, 2)),
            ]
        ),
        axis=0,
    )
    tau = rng.uniform(*TAU_NS, (nant, 2)) * rng.choice((-1.0, 1.0), (nant, 2))
    nu0 = 0.5 * (freq[0] + freq[-1])
    slope = 2 * np.pi * tau[None, :, :] * 1e-9 * (freq - nu0)[:, None, None]
    phase = (phi0 + walk)[:, None] + slope[None]
    return np.exp(1j * phase), tau


def corrupt(model, g, a1, a2, tindex, sigma, rng):
    gp, gq = g[tindex, :, a1], g[tindex, :, a2]  # (row, chan, 2)
    data = np.empty_like(model)
    for c, (i, j) in enumerate(((0, 0), (0, 1), (1, 0), (1, 1))):
        data[..., c] = gp[..., i] * model[..., c] * np.conj(gq[..., j])
    noise = (
        rng.standard_normal(model.shape) + 1j * rng.standard_normal(model.shape)
    ) * (sigma / np.sqrt(2))
    return (data + noise).astype(np.complex64)


def score(sol, row_tindex, g_true, tau_true):
    """Per integration and channel, the gauge-free products of the solved gains of its bin
    against the true gains (phase error, deg); per baseline and hand, |delta (tau_p - tau_q)|
    (ns) against truth."""
    nint, _, nant, _ = g_true.shape
    bin_of = np.full(nint, -1)
    bin_of[row_tindex] = sol.time_bin
    gs = sol.gains[bin_of]  # (int, chan, ant, 2)
    fs = np.broadcast_to(sol.flags, sol.gains.shape)[bin_of]
    p, q = np.triu_indices(nant, 1)
    ps = gs[:, :, p] * np.conj(gs[:, :, q])
    pt = g_true[:, :, p] * np.conj(g_true[:, :, q])
    ok = ~fs[:, :, p] & ~fs[:, :, q]
    phase = np.degrees(np.abs(np.angle((ps / pt)[ok])))
    d = np.asarray(sol.delays)  # (bin, freq bin, ant, 2), ns
    d = d.reshape(d.shape[0], -1, nant, 2)[:, 0]
    dflag = np.asarray(sol.flags).reshape(d.shape[0], -1, nant, 2)[:, 0]
    ddiff = np.abs((d[:, p] - d[:, q]) - (tau_true[p] - tau_true[q])[None])
    dok = ~dflag[:, p] & ~dflag[:, q]
    ddiff = ddiff[dok]
    return {
        "phase_median_deg": float(np.median(phase)),
        "phase_p95_deg": float(np.percentile(phase, 95)),
        "delay_median_ns": float(np.median(ddiff)),
        "delay_p95_ns": float(np.percentile(ddiff, 95)),
        "products": int(ok.sum()),
        "delay_products": int(dok.sum()),
        "time_bins": int(sol.gains.shape[0]),
    }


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
    with core_ms.open_table(work / "SPECTRAL_WINDOW") as t:
        freq = np.asarray(t.getcol("CHAN_FREQ")[0], float)
    rows = np.flatnonzero(c["FIELD_ID"] == FIELD)
    model = c["MODEL_TRUE"][rows]
    flag = np.asarray(c["FLAG"][rows], bool)
    a1, a2 = c["ANTENNA1"][rows], c["ANTENNA2"][rows]
    times, tindex = np.unique(c["TIME"][rows], return_inverse=True)
    tindex = tindex.reshape(-1)
    p1 = unit_power(model, flag, a1, a2, tindex, nant)
    plan = [(sp, s1) for sp in SPREADS for s1 in S1]
    if seed == SEEDS[0]:
        plan += [(sp, np.inf) for sp in NOISELESS]
    cases = []
    for spread, s1 in plan:
        rng = np.random.default_rng([seed, spread, 0 if np.isinf(s1) else int(s1 * 10)])
        walk = 0.0 if np.isinf(s1) else DELTA_DEG
        g, tau = truth(rng, len(times), nant, freq, spread, walk)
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
                "s1": None if np.isinf(s1) else s1, "sigma": float(sigma), "arms": {}}  # fmt: skip
        sols = {}
        for arm, extra in ARMS.items():
            started = time.perf_counter()
            sol = cal_selfcal.solve(
                work, {"type": "Sd", "name": "Sd", "solint": "inf", **extra}, rows=rows,
                field_id=FIELD, input_column="DATA", model_column="MODEL_TRUE",
                weight_column="WEIGHT_SPECTRUM", refant=0, gain_clip=(0.5, 2.0),
            )  # fmt: skip
            s = score(sol, tindex, g, tau)
            s["seconds"] = time.perf_counter() - started
            s["iterations"] = int(sol.iterations)
            s["converged_fraction"] = float(sol.converged_fraction)
            case["arms"][arm] = s
            sols[arm] = sol
        if np.isinf(s1):
            p, q = np.triu_indices(nant, 1)
            pt = g[0][:, p] * np.conj(g[0][:, q])  # (chan, pair, hand): constant gains
            prods = {
                a: sols[a].gains[0][:, p] * np.conj(sols[a].gains[0][:, q])
                for a in ARMS
            }
            case["max_truth_difference_deg"] = {
                a: float(np.degrees(np.abs(np.angle(prods[a] / pt))).max())
                for a in ARMS
            }
            case["max_product_difference_deg"] = float(
                np.degrees(np.abs(np.angle(prods["D"] / prods["L"]))).max()
            )
        cases.append(case)
        print(seed, spread, s1, {a: (round(v["phase_median_deg"], 2), round(v["phase_p95_deg"], 2),
              round(v["delay_p95_ns"], 4), v["iterations"]) for a, v in case["arms"].items()},
              flush=True)  # fmt: skip
    shutil.rmtree(work)
    with open(out / f"sd-{seed}.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump({"seed": seed, "p1_unit": p1, "cases": cases}, f, indent=1)
        f.write("\n")


def rule(out):
    cases = []
    for seed in SEEDS:
        cases += json.loads((out / f"sd-{seed}.json").read_text(encoding="utf-8"))[
            "cases"
        ]
    noisy = [c for c in cases if c["s1"] is not None]
    clean = [c for c in cases if c["s1"] is None]

    def ratio(c, k):
        return c["arms"]["L"][k] / c["arms"]["D"][k]

    phase = [ratio(c, "phase_p95_deg") for c in noisy]
    delay = [ratio(c, "delay_p95_ns") for c in noisy]
    it_l = float(np.median([c["arms"]["L"]["iterations"] for c in noisy]))
    it_d = float(np.median([c["arms"]["D"]["iterations"] for c in noisy]))
    same = max(
        max(c["max_product_difference_deg"], *c["max_truth_difference_deg"].values())
        for c in clean
    )
    if max(phase) > 1.10 or max(delay) > 1.10 or same > 1e-3:
        verdict = "fail"
    elif (
        max(phase) <= 1.05
        and max(delay) <= 1.05
        and min(phase) <= 0.90
        and it_l <= it_d
    ):
        verdict = "pass"
    else:
        verdict = "no difference that matters"
    rows = [
        {"seed": c["seed"], "spread_deg": c["spread_deg"], "s1": c["s1"],
         **{f"{a}_{k}": c["arms"][a][k] for a in ARMS for k in
            ("phase_median_deg", "phase_p95_deg", "delay_median_ns", "delay_p95_ns",
             "iterations", "converged_fraction")},
         **({"max_product_difference_deg": c["max_product_difference_deg"],
             "max_truth_difference_deg": c["max_truth_difference_deg"]}
            if c["s1"] is None else {})}
        for c in cases
    ]  # fmt: skip
    with open(out / "score.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(
            {"note": "research/sd-step-534.md section 4", "rows": rows,
             "phase_ratio": {"worst": max(phase), "best": min(phase)},
             "delay_ratio": {"worst": max(delay), "best": min(delay)},
             "median_iterations": {"D": it_d, "L": it_l},
             "noiseless_max_difference_deg": same, "verdict": verdict}, f, indent=1,
        )  # fmt: skip
        f.write("\n")
    for r in rows:
        print(r)
    print("phase worst", round(max(phase), 3), "best", round(min(phase), 3), "delay worst",
          round(max(delay), 3), "best", round(min(delay), 3), "iterations D", it_d, "L", it_l,
          "noiseless", same, verdict)  # fmt: skip


def main(out, what):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    if what == "score":
        rule(out)
    else:
        run(out, int(what))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
