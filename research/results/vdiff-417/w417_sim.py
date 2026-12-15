"""#417 cut (research/vdiff-reweight-417.md section 3): weights-48's simulations
(research/results/weights-k-scripts/w48_sim.py) plus the case vsky, scored for
apply.reweight modes stokes_v and stokes_v_diff.

    python w417_sim.py OUT      # rang venv: the MSs, the weights and OUT/score.json
"""

import json
import os
import shutil
import sys
import zlib
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "weights-k-scripts"))
import w48_sim as w48

CASES = ("clean", "rfi", "short", "baseline-excess", "vsky")
MODES, STATS = ("stokes_v", "stokes_v_diff"), ("classic", "mad", "clipped")
w48.CASES["vsky"] = (20, 20, 20)
SKY_SIGMA, SKY_PERIOD_S = 3.0, 600.0


def sky_baselines(a1, a2):
    lo, hi = np.minimum(a1, a2), np.maximum(a1, a2)
    return (hi == lo + 1) & (lo < 10)


def add_vsky(ms, sig, a1, a2):
    """V = 3 sigma cos(2 pi t / 600 s + phi_bl) on the 10 shortest baselines:
    XY += i V, YX -= i V, so that (XY - YX)/2i gains V."""
    from rang import core_ms
    from rang import core_writeback as wb

    with core_ms.open_table(ms) as t:
        time = np.asarray(t.getcol("TIME"), np.float64)
        data = np.asarray(t.getcol("CORRECTED_DATA"))
    rng = np.random.default_rng(zlib.crc32(b"w417-vsky"))
    phi = rng.uniform(0, 2 * np.pi, (w48.NANT, w48.NANT))
    sky = sky_baselines(a1, a2)
    t0 = time.min()
    v = np.zeros(sig.shape)
    arg = 2 * np.pi * (time - t0) / SKY_PERIOD_S + phi[a1, a2]
    v[sky] = (SKY_SIGMA * sig * np.cos(arg)[:, None])[sky]
    data[..., 1] += 1j * v
    data[..., 2] -= 1j * v
    with wb.WriteBack(ms, stage="w417") as w:
        w.write("CORRECTED_DATA", 0, data.astype(np.complex64))
    return sky


def main(out):
    os.environ.setdefault("RAYON_NUM_THREADS", "4")
    w1 = w48._w1()
    out.mkdir(parents=True, exist_ok=True)
    score = {"bounds": {}}
    for case in CASES:
        ms = out / f"{case}.ms"
        if ms.exists():
            shutil.rmtree(ms)
        sig, a1, a2, _ = w48.make_ms(ms, case, w1)
        sky = add_vsky(ms, sig, a1, a2) if case == "vsky" else None
        sigma2 = np.repeat((sig**2)[..., None], 4, -1)
        nb = w48.NCHAN // w48.CHANBIN
        blk = sigma2.reshape(sigma2.shape[0], nb, w48.CHANBIN, 4).mean(2)
        floor = w48.e_of(
            (1 / np.repeat(blk, w48.CHANBIN, axis=1)).astype(np.float32), sigma2
        )
        b = None if case == "vsky" else w48.bounds(case)
        score["bounds"][case] = b if b else "sky baselines median in [0.95, 1.05]"
        arms = {"block_ideal": {"e": floor}}
        for mode in MODES:
            for stat in STATS:
                w, filled = w48.rang_weights(ms, mode, stat, w48.DEFAULTS)
                ratio = w[w > 0] * sigma2[w > 0]
                e = w48.e_of(w, sigma2)
                a = {
                    "median_ratio": float(np.median(ratio)),
                    "e": e,
                    "e_minus_floor": e - floor,
                    "unflagged_cells_at_weight_0": int((w == 0).sum()),
                    "filled": filled,
                }
                if sky is not None:
                    ws, s2 = w[sky], sigma2[sky]
                    a["sky_median_ratio"] = float(np.median(ws[ws > 0] * s2[ws > 0]))
                    a["pass"] = bool(0.95 <= a["sky_median_ratio"] <= 1.05)
                elif b is not None:
                    lo, hi, de = b
                    ok = e <= floor + de
                    if lo is not None:
                        ok &= lo <= a["median_ratio"] <= hi
                    if case == "short":
                        ok &= a["unflagged_cells_at_weight_0"] == 0
                    a["pass"] = bool(ok)
                arms[f"{mode}-{stat}"] = a
        score[case] = arms
        shutil.rmtree(ms)
    gated = [score[c]["stokes_v_diff-clipped"]["pass"] for c in CASES]
    score["rule_pass"] = bool(all(gated))
    (out / "score.json").write_text(
        json.dumps(score, indent=1) + "\n", encoding="utf-8"
    )
    print(json.dumps({c: {k: (v.get("median_ratio"), v.get("sky_median_ratio"),
                              v.get("e_minus_floor"), v.get("pass"))
                          for k, v in score[c].items() if k.endswith("clipped")}
                      for c in CASES}, indent=1))  # fmt: skip
    print("rule_pass", score["rule_pass"])


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
