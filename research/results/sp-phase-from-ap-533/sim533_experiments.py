"""#533 post-hoc experiments (research/sp-phase-from-ap-533.md section 6): the phase kernel with
an experimental patch (exp-kernel.patch, applied to core/src/cal/diag.rs at 982af912, not
committed), one arm per run:

    ARM=R RANG_EXP_PHASE_RAW=1 python sim533_experiments.py OUT SEED   # raw residual: raw-SEED.json
    ARM=M RANG_EXP_PHASE_ML=1  python sim533_experiments.py OUT SEED   # least squares: ml-SEED.json

Otherwise as sim533.py (its simulation and score, copied).
"""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from rang import cal_selfcal, core_ms
from rang import core_ms_write as tables

ROOT = Path(__file__).resolve().parents[3]
SEEDS = (533, 534, 535)
FIELD = 3
SPREADS = (30, 90, 180)
S1 = (2.0, 10.0)
DELTA_DEG = 0.5
ARM = os.environ["ARM"]  # R or M, named for the files
ARMS = {ARM: {}}
NAME = {"R": "raw", "M": "ml"}[ARM]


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
    for spread in SPREADS:
        for s1 in S1:
            rng = np.random.default_rng([seed, spread, int(s1 * 10)])
            g = spread_start(truth_gains(rng, len(times), nant, DELTA_DEG), spread)
            sigma = np.sqrt(p1) / s1
            data = corrupt(model, g, a1, a2, tindex, sigma, rng)
            full = np.asarray(columns(work, ["DATA"])["DATA"])
            full[rows] = data
            wsp = np.zeros(full.shape, np.float32)
            wsp[rows] = 1.0 / sigma**2
            with tables.open_table(work, readonly=False) as t:
                t.putcol("DATA", full)
                t.putcol("WEIGHT_SPECTRUM", wsp)
            case = {"seed": seed, "spread_deg": spread, "s1": s1, "sigma": float(sigma),
                    "arms": {}}  # fmt: skip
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
            cases.append(case)
            print(seed, spread, s1, {a: (round(v["phase_median_deg"], 2),
                  round(v["phase_p95_deg"], 2), v["iterations"]) for a, v in
                  case["arms"].items()}, flush=True)  # fmt: skip
    shutil.rmtree(work)
    with open(out / f"{NAME}-{seed}.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump({"seed": seed, "p1_unit": p1, "cases": cases}, f, indent=1)
        f.write("\n")


def main(out, what):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    run(out, int(what))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
