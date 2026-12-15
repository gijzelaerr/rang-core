# SPDX-License-Identifier: MIT
"""T2 of research/tricolour-exact-185.md: rang's uvcontsub step against
Tricolour 0.2.1's own `uvcontsub_flagger`, cell for cell, on synthetic windows.

Two parts, two environments:

    python step185.py rang OUT.npz          # repo venv, python/ on PYTHONPATH
    python step185.py tricolour OUT.npz     # a venv with tricolour 0.2.1

The first writes, per case, rang's window intensity, the step's input flags
and rang's output flags with `transform_precision` float64 and complex64. The
second runs Tricolour on the same intensity and input flags and prints the
differing cells per case.
"""

import json
import sys

import numpy as np

SEEDS = (560, 561, 562)
NCHANS = (256, 1000, 1024, 4096)
OR_FROM = (1, 0)
NANT, NTIME = 4, 32  # 6 cross baselines


def synthetic(seed, nchan):
    rng = np.random.default_rng(seed * 100003 + nchan)
    pairs = [(a, b) for a in range(NANT) for b in range(a + 1, NANT)]
    a1 = np.repeat([p[0] for p in pairs], NTIME)
    a2 = np.repeat([p[1] for p in pairs], NTIME)
    times = np.tile(4.8e9 + 8.0 * np.arange(NTIME), len(pairs))
    order = np.lexsort((a2, a1, times))
    a1, a2, times = a1[order], a2[order], times[order]
    nrow = len(times)
    x = np.linspace(-1, 1, nchan)
    band = 10.0 * (1 + 0.3 * x - 0.2 * x**2 + 0.05 * np.sin(7 * x))
    data = np.empty((nrow, nchan, 4), np.complex128)
    for c in range(4):
        level = band if c in (0, 3) else 0.05 * band
        noise = rng.standard_normal((nrow, nchan)) + 1j * rng.standard_normal(
            (nrow, nchan)
        )
        data[:, :, c] = level[None, :] + rng.uniform(0.5, 2.0) * noise
    # narrow-band RFI on a few channels, broadband bursts on a few rows
    for _ in range(max(3, nchan // 100)):
        ch = rng.integers(0, nchan)
        rows = rng.random(nrow) < rng.uniform(0.1, 0.9)
        data[rows, ch, :] += rng.uniform(5, 200)
    for _ in range(3):
        row = rng.integers(0, nrow)
        data[row, :, :] += rng.uniform(5, 50)
    flags = np.zeros((nrow, nchan, 4), bool)
    flags[:, rng.integers(0, nchan, size=max(2, nchan // 200)), :] = True
    flags[rng.random((nrow, nchan)) < 0.002, :] = True
    return data.astype(np.complex64), flags, a1, a2, times


def run_rang(out):
    from rang import core_flag

    pos = np.array([[0, 0, 0], [100, 0, 0], [0, 250, 0], [400, 300, 0]], float)
    arrays = {}
    for seed in SEEDS:
        for nchan in NCHANS:
            data, flags, a1, a2, times = synthetic(seed, nchan)
            freq = 1.284e9 + 208984.375 * np.arange(nchan)
            width = np.full(nchan, 208984.375)
            for or_from in OR_FROM:
                key = f"s{seed}_n{nchan}_o{or_from}"
                for precision in ("float64", "complex64"):
                    strategies = [
                        {"name": "input", "task": "combine_with_input_flags", "kwargs": {}},
                        {
                            "name": "uvcontsub",
                            "task": "uvcontsub_flagger",
                            "kwargs": {
                                "or_original_from_cycle": or_from,
                                "transform_precision": precision,
                            },
                        },
                    ]  # fmt: skip
                    res = core_flag.flag_rows(
                        data, flags, a1, a2, times, pos, freq, width,
                        [9, 10, 11, 12], strategies, masks=[],
                    )  # fmt: skip
                    stages = [np.array(v, bool) for v in res["stages"].values()]
                    arrays[f"{key}_in"] = stages[0]
                    arrays[f"{key}_{precision}"] = stages[1]
                arrays[f"{key}_vis"] = np.asarray(res["intensity"])
    np.savez_compressed(out, **arrays)
    print(f"wrote {len(arrays)} arrays to {out}")


def run_tricolour(out):
    import tricolour
    from tricolour.flagging import uvcontsub_flagger

    z = np.load(out)
    report = {"tricolour": getattr(tricolour, "__version__", "?"),
              "numpy": np.__version__, "cases": {}}  # fmt: skip
    for seed in SEEDS:
        for nchan in NCHANS:
            for or_from in OR_FROM:
                key = f"s{seed}_n{nchan}_o{or_from}"
                vis = z[f"{key}_vis"].copy()
                want = uvcontsub_flagger(
                    vis, z[f"{key}_in"].copy(), or_original_from_cycle=or_from
                )
                row = {"cells": int(want.size), "tricolour_flagged": int(want.sum())}
                for precision in ("float64", "complex64"):
                    got = z[f"{key}_{precision}"]
                    row[precision] = int((got != want).sum())
                report["cases"][key] = row
                print(key, row)
    worst = max(r["complex64"] for r in report["cases"].values())
    report["complex64_worst"] = worst
    report["pass"] = worst == 0
    print("PASS" if worst == 0 else "FAIL", "complex64 worst", worst)
    return report


if __name__ == "__main__":
    mode, path = sys.argv[1], sys.argv[2]
    if mode == "rang":
        run_rang(path)
    else:
        rep = run_tricolour(path)
        if len(sys.argv) > 3:
            with open(sys.argv[3], "w") as f:
                json.dump(rep, f, indent=1, sort_keys=True)
