"""#121 stage 0 (research/selfcal-solint-auto-121.md section 3): C5's c5pa MS with new drifting
gains and noise; Sp and Sa solved with `solint: auto` and fixed intervals, scored per integration
against the true gains.

    python sim121.py OUT         # rang venv, repository root on PYTHONPATH's `python`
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
SEED = 121
FIELD = 3
S1 = (10.0, 2.0, 0.5)
DELTA_DEG = (0.5, 3.0)
FIXED = (1, 2, 4, 8, "inf")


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


def main(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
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
    work = out / "work.ms"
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
    results = []
    for delta in DELTA_DEG:
        for s1 in S1:
            rng = np.random.default_rng([SEED, int(delta * 10), int(s1 * 10)])
            g = truth_gains(rng, len(times), nant, delta)
            sigma = np.sqrt(p1) / s1
            data = corrupt(model, g, a1, a2, tindex, sigma, rng)
            full = np.asarray(columns(work, ["DATA"])["DATA"])
            full[rows] = data
            wsp = np.zeros(full.shape, np.float32)
            wsp[rows] = 1.0 / sigma**2
            with tables.open_table(work, readonly=False) as t:
                t.putcol("DATA", full)
                t.putcol("WEIGHT_SPECTRUM", wsp)
            case = {"delta_deg": delta, "s1": s1, "sigma": float(sigma), "arms": {}}
            for kind in ("Sp", "Sa"):
                case["arms"][kind] = {}
                for solint in ("auto", *FIXED):
                    started = time.perf_counter()
                    sol = cal_selfcal.solve(
                        work, {"type": kind, "name": kind, "solint": solint}, rows=rows,
                        field_id=FIELD, input_column="DATA", model_column="MODEL_TRUE",
                        weight_column="WEIGHT_SPECTRUM", refant=0, gain_clip=(0.5, 2.0),
                    )  # fmt: skip
                    s = score(sol, tindex, g, kind)
                    s["seconds"] = time.perf_counter() - started
                    if solint == "auto":
                        s["auto"] = sol.settings["solint_auto"]
                    case["arms"][kind][str(solint)] = s
            results.append(case)
            print(
                delta, s1,
                {k: {a: round(v["phase_p95_deg" if k == "Sp" else "amp_p95"], 4)
                     for a, v in arms.items()} for k, arms in case["arms"].items()},
                {k: arms["auto"]["auto"]["solint"] for k, arms in case["arms"].items()},
                flush=True,
            )  # fmt: skip
    verdicts = []
    worst = 0.0
    for case in results:
        for kind, metric in (("Sp", "phase_p95_deg"), ("Sa", "amp_p95")):
            arms = case["arms"][kind]
            best = min(arms[str(f)][metric] for f in FIXED)
            ratio = arms["auto"][metric] / best
            worst = max(worst, ratio)
            verdicts.append(
                {"delta_deg": case["delta_deg"], "s1": case["s1"], "term": kind,
                 "auto": arms["auto"][metric], "best_fixed": best, "ratio": ratio,
                 "fixed8": arms["8"][metric]}
            )  # fmt: skip
    if worst <= 1.25:
        verdict = "pass"
    elif worst > 1.5:
        verdict = "fail"
    else:
        verdict = "no difference that matters"
    with open(out / "score.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(
            {"note": "research/selfcal-solint-auto-121.md section 3", "seed": SEED,
             "p1_unit": p1, "cases": results, "ratios": verdicts, "worst_ratio": worst,
             "verdict": verdict}, f, indent=1,
        )  # fmt: skip
        f.write("\n")
    for v in verdicts:
        print(v)
    print("worst", round(worst, 3), verdict)


if __name__ == "__main__":
    main(sys.argv[1])
