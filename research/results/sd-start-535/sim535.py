# SPDX-License-Identifier: MIT
"""#535 cut (research/sd-start-535.md section 4): #534's design (C5's c5pa MS, field 3,
gains exp(i(phi0 + w(t) + 2 pi tau (nu - nu0))), tau = +-U(0.05, 0.4) ns per antenna and hand,
phi0 spread over +-30, 90 and 180 degrees, a 0.5 degree per-integration walk, s1 2 and 10),
fresh seeds 548-550, solint inf; arms D (Sd as now, zero start) and Z (Sd `start: offset`);
two noiseless cases (seed 548, +-30 and +-180 deg) with constant gains.

    python sim535.py OUT SEED    # one seed (6 or 8 cases): OUT/sd-SEED.json
    python sim535.py OUT score   # the frozen rule: OUT/score.json
    ... --amendment 1            # section 6: seeds 551-553, arm Z is `start: phase`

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
SEEDS = (548, 549, 550)
FIELD = 3
SPREADS = (30, 90, 180)
S1 = (2.0, 10.0)
DELTA_DEG = 0.5
TAU_NS = (0.05, 0.4)
ARMS = {"D": {}, "Z": {"start": "offset"}}
# Amendment 1 (research/sd-start-535.md section 6): `--amendment 1` as a third argument.
# The arm keeps the name Z in the outputs, so section 4's rule reads it unchanged.
if "--amendment" in sys.argv and sys.argv[sys.argv.index("--amendment") + 1] == "1":
    SEEDS = (551, 552, 553)
    ARMS = {"D": {}, "Z": {"start": "phase"}}
CAPTURED_NS = 1.0
NOISELESS = (30, 180)  # seed 548 only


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
    # #535: antenna-hands whose delay, referenced to antenna 0, is off by more than
    # CAPTURED_NS (the first sidelobe is at 1.43 / bandwidth, 1.67 ns)
    ref = (d - d[:, :1]) - (tau_true - tau_true[:1])[None]
    rok = ~dflag & ~dflag[:, :1]
    captured = int(((np.abs(ref) > CAPTURED_NS) & rok).sum())

    # Post hoc (2026-12-15, seed 550): an arm whose solutions are all flagged leaves no
    # product to score; it scores worst (inf), not a crash. The rule is unchanged.
    def pct(x, q):
        return float(np.percentile(x, q)) if x.size else float("inf")

    return {
        "captured": captured,
        "phase_median_deg": pct(phase, 50),
        "phase_p95_deg": pct(phase, 95),
        "delay_median_ns": pct(ddiff, 50),
        "delay_p95_ns": pct(ddiff, 95),
        "flagged_fraction": float(np.asarray(sol.flags).mean()),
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
                np.degrees(np.abs(np.angle(prods["D"] / prods["Z"]))).max()
            )
        cases.append(case)
        print(seed, spread, s1, {a: (round(v["phase_median_deg"], 2), round(v["phase_p95_deg"], 2),
              round(v["delay_p95_ns"], 4), v["captured"], v["iterations"]) for a, v in case["arms"].items()},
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
    clean = {c["spread_deg"]: c for c in cases if c["s1"] is None}

    def ratio(c, k):
        return c["arms"]["Z"][k] / c["arms"]["D"][k]

    phase = [ratio(c, "phase_p95_deg") for c in noisy]
    delay = [ratio(c, "delay_p95_ns") for c in noisy]
    delay180 = [ratio(c, "delay_p95_ns") for c in noisy if c["spread_deg"] == 180]
    captured_ok = all(
        c["arms"]["Z"]["captured"] <= c["arms"]["D"]["captured"] for c in noisy
    )
    n180 = clean[180]
    noiseless_ok = (
        n180["arms"]["Z"]["captured"] == 0
        and n180["max_truth_difference_deg"]["Z"] <= 1e-3
        and clean[30]["max_product_difference_deg"] <= 1e-3
    )
    if max(phase) > 1.10 or max(delay) > 1.10 or not noiseless_ok:
        verdict = "fail"
    elif (
        captured_ok
        and max(phase) <= 1.05
        and max(delay) <= 1.05
        and min(delay180) <= 0.90
    ):
        verdict = "pass"
    else:
        verdict = "no difference that matters"
    rows = [
        {"seed": c["seed"], "spread_deg": c["spread_deg"], "s1": c["s1"],
         **{f"{a}_{k}": c["arms"][a][k] for a in ARMS for k in
            ("phase_median_deg", "phase_p95_deg", "delay_median_ns", "delay_p95_ns",
             "captured", "iterations", "converged_fraction")},
         **({"max_product_difference_deg": c["max_product_difference_deg"],
             "max_truth_difference_deg": c["max_truth_difference_deg"]}
            if c["s1"] is None else {})}
        for c in cases
    ]  # fmt: skip
    with open(out / "score.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(
            {"note": "research/sd-start-535.md section 4", "rows": rows,
             "phase_ratio": {"worst": max(phase), "best": min(phase)},
             "delay_ratio": {"worst": max(delay), "best": min(delay),
                             "best_180": min(delay180)},
             "captured_at_most_d": captured_ok, "noiseless_ok": noiseless_ok,
             "verdict": verdict}, f, indent=1,
        )  # fmt: skip
        f.write("\n")
    for r in rows:
        print(r)
    print("phase worst", round(max(phase), 3), "best", round(min(phase), 3), "delay worst",
          round(max(delay), 3), "best 180", round(min(delay180), 3), "captured ok",
          captured_ok, "noiseless ok", noiseless_ok, verdict)  # fmt: skip


def main(out, what):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    if what == "score":
        rule(out)
    else:
        run(out, int(what))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
