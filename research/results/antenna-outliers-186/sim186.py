"""#186 stage 0 (research/antenna-outliers-186.md section 3): injected antenna-local RFI flagged by
the shipped Tricolour strategy (T) and by the same strategy with `antenna_outliers` before
`flag_autos` (T+A), through `rang.core_flag.flag_rows`.

    python sim186.py OUT SEED LEVEL   # one seed and level, both arms: OUT/run-SEED-LEVEL.json
    python sim186.py OUT              # pools the run files into OUT/score.json

Each run file takes about 5 minutes and 9 GB of memory on 4 cores.
"""

import json
import sys
import time
from pathlib import Path

import numpy as np
from rang import core_flag

SEEDS = (186, 187, 188)
LEVELS = (10.0, 2.0)
NANT, NTIME, NCHAN = 64, 120, 512
CORR = np.array([9, 10, 11, 12], np.int32)  # XX XY YX YY
CLEAN_MARGIN = 3


def strategies(with_task):
    path = Path(core_flag.__file__).resolve().parent / "data" / "tricolour-default.yaml"
    steps = core_flag.parse_strategy(path.read_text(encoding="utf-8"))
    if with_task:
        at = [s["task"] for s in steps].index("flag_autos")
        steps.insert(
            at, {"name": "antenna_outliers", "task": "antenna_outliers", "kwargs": {}}
        )
    return steps


def events(rng):
    """The seed's events: kind, baselines (None: every baseline), channels, dumps."""
    ants = rng.choice(NANT, 5, replace=False)

    def chans(lo, hi):
        w = int(rng.integers(lo, hi + 1))
        c0 = int(rng.integers(0, NCHAN - w))
        return c0, c0 + w

    out = []
    for k in range(2):
        out.append(("wide", ("ant", int(ants[k])), chans(20, 80), (0, NTIME)))
    for k in range(2, 4):
        out.append(("narrow", ("ant", int(ants[k])), chans(1, 8), (0, NTIME)))
    n = int(rng.integers(2, 17))
    t0 = int(rng.integers(0, NTIME - n))
    out.append(("burst", ("ant", int(ants[4])), chans(1, 8), (t0, t0 + n)))
    for _ in range(2):
        out.append(("carrier", None, chans(1, 4), (0, NTIME)))
    for _ in range(2):
        a, b = sorted(rng.choice(NANT, 2, replace=False).tolist())
        out.append(("single", ("bl", (a, b)), chans(1, 8), (0, NTIME)))
    return out


def baseline_mask(target, a1, a2):
    if target is None:
        return np.ones(len(a1), bool)
    kind, v = target
    if kind == "ant":
        return (a1 == v) | (a2 == v)
    return (a1 == v[0]) & (a2 == v[1])


def simulate(seed, level, a1, a2, evs):
    """(row, chan, corr) complex64, rows time-major (t * nbl + b)."""
    rng = np.random.default_rng([seed, int(level * 10)])
    nbl = len(a1)
    nrow = NTIME * nbl
    data = np.empty((nrow, NCHAN, 4), np.complex64)
    scale = np.float32(np.sqrt(0.5))
    for k in range(4):
        re = rng.standard_normal((nrow, NCHAN), dtype=np.float32) * scale
        im = rng.standard_normal((nrow, NCHAN), dtype=np.float32) * scale
        data[:, :, k].real = re
        data[:, :, k].imag = im
        del re, im
    data[:, :, 0] += 5.0
    data[:, :, 3] += 5.0
    view = data.reshape(NTIME, nbl, NCHAN, 4)
    for _, target, (c0, c1), (t0, t1) in evs:
        bl = np.flatnonzero(baseline_mask(target, a1, a2))
        shape = (t1 - t0, len(bl), c1 - c0)
        rfi = (rng.standard_normal(shape) + 1j * rng.standard_normal(shape)) * np.sqrt(
            0.5
        )
        # Fancy indexing on the baseline axis reads a copy: add, then write back.
        tt, bb, cc = np.ix_(np.arange(t0, t1), bl, np.arange(c0, c1))
        view[tt, bb, cc, 0] += (level * rfi).astype(np.complex64)
    return data


def score(flags3, a1, a2, evs):
    """flags3: (time, bl, chan) bool."""
    res = {}
    counts = {}
    clean = np.ones(flags3.shape, bool)
    for kind, target, (c0, c1), (t0, t1) in evs:
        bl = baseline_mask(target, a1, a2)
        hit = flags3[t0:t1][:, bl, c0:c1]
        n, f = counts.get(kind, (0, 0))
        counts[kind] = (n + hit.size, f + int(hit.sum()))
        lo, hi = max(0, c0 - CLEAN_MARGIN), min(NCHAN, c1 + CLEAN_MARGIN)
        clean[:, :, lo:hi] = False
        if target is not None:
            clean[:, bl, :] = False
    for kind, (n, f) in counts.items():
        res[kind] = [n, f]
    res["clean"] = [int(clean.sum()), int(flags3[clean].sum())]
    return res


def geometry():
    i, j = np.triu_indices(NANT, 1)
    a1, a2 = i.astype(np.int32), j.astype(np.int32)
    return a1, a2


def run(out, seed, level):
    a1, a2 = geometry()
    nbl = len(a1)
    rng0 = np.random.default_rng(0)
    pos = np.zeros((NANT, 3))
    pos[:, :2] = rng0.uniform(-4000, 4000, (NANT, 2))
    pos[:, 2] = 6.371e6
    chan_freq = np.linspace(1300e6, 1400e6, NCHAN)
    chan_width = np.full(NCHAN, chan_freq[1] - chan_freq[0])
    times = np.repeat(np.arange(NTIME, dtype=np.float64) * 8.0, nbl)
    ant1 = np.tile(a1, NTIME)
    ant2 = np.tile(a2, NTIME)
    arms = {"T": strategies(False), "T+A": strategies(True)}
    evs = events(np.random.default_rng(seed))
    data = simulate(seed, level, a1, a2, evs)
    flags = np.zeros(data.shape, bool)
    runs = []
    for arm, steps in arms.items():
        t = time.perf_counter()
        r = core_flag.flag_rows(
            data, flags, ant1, ant2, times, pos, chan_freq, chan_width, CORR, steps,
            masks=[], want_intensity=False, want_stages=False,
        )  # fmt: skip
        wall = time.perf_counter() - t
        # flag_rows orders baselines as unique_baselines, which is (a1, a2) sorted: the
        # same order as triu_indices here, and rows are time-major.
        f3 = r["flags"][:, :, 0].reshape(NTIME, nbl, NCHAN)
        s = score(f3, a1, a2, evs)
        runs.append({"seed": seed, "level": level, "arm": arm, "wall_s": wall, **s})
        print(seed, level, arm, round(wall, 1), s, flush=True)
        del r, f3
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    events_json = [[k, t, list(c), list(d)] for k, t, c, d in evs]
    with open(
        out / f"run-{seed}-{level:g}.json", "w", encoding="utf-8", newline="\n"
    ) as f:
        json.dump({"events": events_json, "runs": runs}, f, indent=1)
        f.write("\n")


def pool(out):
    out = Path(out)
    runs = []
    for seed in SEEDS:
        for level in LEVELS:
            with open(out / f"run-{seed}-{level:g}.json", encoding="utf-8") as f:
                runs += json.load(f)["runs"]
    arms = ("T", "T+A")
    nbl = len(geometry()[0])
    pooled = {}
    for run in runs:
        key = f"{run['arm']}@{run['level']:g}"
        p = pooled.setdefault(key, {})
        for kind in ("wide", "narrow", "burst", "carrier", "single", "clean"):
            n, f = p.get(kind, (0, 0))
            p[kind] = (n + run[kind][0], f + run[kind][1])
    rates = {k: {kind: f / n for kind, (n, f) in v.items()} for k, v in pooled.items()}

    def recall(arm, level):
        p = pooled[f"{arm}@{level:g}"]
        n = p["wide"][0] + p["narrow"][0]
        return (p["wide"][1] + p["narrow"][1]) / n

    r10 = {arm: recall(arm, 10.0) for arm in arms}
    r2 = {arm: recall(arm, 2.0) for arm in arms}
    c = max(
        rates[f"T+A@{lv:g}"]["clean"] - rates[f"T@{lv:g}"]["clean"] for lv in LEVELS
    )
    if c <= 0.002 and (r10["T+A"] >= r10["T"] + 0.05 or r2["T+A"] >= r2["T"] + 0.10):
        verdict = "pass"
    elif c > 0.01:
        verdict = "fail"
    else:
        verdict = "no difference that matters"
    result = {
        "note": "research/antenna-outliers-186.md section 3",
        "seeds": SEEDS,
        "levels": LEVELS,
        "shape": {"nant": NANT, "nbl": nbl, "ntime": NTIME, "nchan": NCHAN},
        "runs": runs,
        "rates": rates,
        "R10": r10,
        "R2": r2,
        "C": c,
        "verdict": verdict,
    }
    with open(out / "score.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(result, f, indent=1)
        f.write("\n")
    print(json.dumps({"R10": r10, "R2": r2, "C": c, "verdict": verdict}))


if __name__ == "__main__":
    if len(sys.argv) == 4:
        run(sys.argv[1], int(sys.argv[2]), float(sys.argv[3]))
    else:
        pool(sys.argv[1])
