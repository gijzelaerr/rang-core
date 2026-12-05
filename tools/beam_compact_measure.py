# SPDX-License-Identifier: MIT
"""Measure the compact scaled beam (issue #61) against the holography, as
frozen in research/beam-model-61.md.

    python tools/beam_compact_measure.py tune  RUN_ROOT BAND
    python tools/beam_compact_measure.py fit   RUN_ROOT BAND --factor F --lam L
    python tools/beam_compact_measure.py score RUN_ROOT BAND

RUN_ROOT holds `L/` and `UHF/` products (`beam_holography.fetch_product`
layout) and, for L, `gambit-data/` (GAMBIT's released `beam_mean.npy` and
`transformations.npy`). `tune` and `fit` read fit channels only; `score` is
the single held-out read and writes `<BAND>/score.json`.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))

from rang import beam_compact as bc

USABLE = {"L": np.arange(900), "UHF": np.arange(1024)}


def katbeam_name(band):
    """The band's katbeam model, as the pipeline selects it. (The nash run of
    2026-12-05 used the same two names through a local table, because its
    run-root copy of the package had no `rang.meerkat`.)"""
    from rang.meerkat import katbeam_model

    return katbeam_model(band=band)


def prepare(root, band):
    power, freq, margin = bc.load_average(Path(root) / band)
    usable = USABLE[band]
    sigma = bc.channel_noise(power, margin)
    good_all = np.isfinite(sigma) & (sigma <= 5 * np.median(sigma[usable]))
    good_all &= np.all(np.isfinite(power), axis=(1, 2))
    split = bc.split_channels(usable, good_all[usable])
    return power, freq, margin, sigma, split


def mean_scores(
    rows, keys=("msd_main", "msd_inner", "msd_full", "e99_main", "chi2_5sigma")
):
    if not rows:
        return {"n": 0}
    out = {"n": len(rows)}
    for k in keys:
        values = np.array([r[k] for r in rows])
        out[k] = float(np.median(values)) if k == "e99_main" else float(np.mean(values))
    return out


def cmd_tune(args):
    power, freq, margin, sigma, split = prepare(args.root, args.band)
    train = np.setdiff1d(split["fit"], split["validation"])
    x, y = np.meshgrid(margin, margin)
    results = []
    for factor in (1, 2):
        for lam in (1e-4, 1e-3, 1e-2):
            t = time.perf_counter()
            model = bc.fit_scaled_beam(
                power[train],
                freq[train],
                margin,
                factor=factor,
                lam=lam,
                rounds=args.rounds,
            )
            rows = [
                bc.score_map(
                    model.power(x, y, freq[k]), power[k], margin, freq[k], sigma[k]
                )
                for k in split["validation"]
            ]
            row = {"factor": factor, "lam": lam, "wall_s": time.perf_counter() - t}
            row.update(mean_scores(rows))
            print(json.dumps(row), flush=True)
            results.append(row)
    out = Path(args.root) / args.band / "tune.json"
    out.write_text(
        json.dumps(
            {"split": {k: v.tolist() for k, v in split.items()}, "results": results},
            indent=1,
        )
    )


def cmd_fit(args):
    power, freq, margin, sigma, split = prepare(args.root, args.band)
    fit = split["fit"]
    t = time.perf_counter()
    model = bc.fit_scaled_beam(
        power[fit],
        freq[fit],
        margin,
        factor=args.factor,
        lam=args.lam,
        rounds=args.rounds,
        log=print,
    )
    wall = time.perf_counter() - t
    path = Path(args.root) / args.band / "scaled_beam.npz"
    model.save(path)
    x, y = np.meshgrid(margin, margin)
    fit_rows = [
        bc.score_map(model.power(x, y, freq[k]), power[k], margin, freq[k], sigma[k])
        for k in fit
    ]
    info = {
        "band": args.band,
        "factor": args.factor,
        "lam": args.lam,
        "rounds": args.rounds,
        "fit_wall_s": wall,
        "model": str(path),
        "sha256": bc.sha256_file(path),
        "nbytes": model.nbytes(),
        "fit_channels": len(fit),
        "fit_scores": mean_scores(fit_rows),
        "split_counts": {k: len(v) for k, v in split.items()},
        "dropped": split["dropped"].tolist(),
    }
    if args.band == "L":
        info["gambit_orientation"] = gambit_orientation(args.root, power, fit)
    (Path(args.root) / args.band / "fit.json").write_text(json.dumps(info, indent=1))
    print(json.dumps(info, indent=1))


def load_gambit(root):
    d = Path(root) / "gambit-data"
    base = np.load(d / "beam_mean.npy", allow_pickle=False).astype(float)
    t = np.load(d / "transformations.npy", allow_pickle=False).astype(float)
    return base, t[0], t[2], t[4]


def gambit_map(gambit, k, orientation):
    base, s, sl, sm = gambit
    out = bc.gambit_power(base, s[k], sl[k], sm[k], orientation)
    n = out.shape[0]
    return out / out[n // 2, n // 2]


def gambit_orientation(root, power, fit):
    """Orientation of GAMBIT's grid against the product's, chosen on fit
    channels only (the lowest mean full-grid MSD)."""
    gambit = load_gambit(root)
    channels = fit[fit < 900][::8]
    msd = {}
    for o in range(8):
        msd[o] = float(
            np.mean(
                [np.mean((gambit_map(gambit, k, o) - power[k]) ** 2) for k in channels]
            )
        )
    best = min(msd, key=msd.get)
    return {"best": best, "msd_full_by_orientation": msd, "channels": len(channels)}


def interp_map(power, freq, fit, k):
    f = freq[fit]
    j = np.searchsorted(f, freq[k])
    if j == 0:
        return power[fit[0]]
    if j == len(f):
        return power[fit[-1]]
    w = (freq[k] - f[j - 1]) / (f[j] - f[j - 1])
    return (1 - w) * power[fit[j - 1]] + w * power[fit[j]]


def cmd_score(args):
    from katbeam import JimBeam

    root = Path(args.root)
    power, freq, margin, sigma, split = prepare(root, args.band)
    fit_info = json.loads((root / args.band / "fit.json").read_text())
    model = bc.ScaledBeam.load(root / args.band / "scaled_beam.npz")
    assert bc.sha256_file(root / args.band / "scaled_beam.npz") == fit_info["sha256"]
    jim = JimBeam(katbeam_name(args.band))
    jim_lo, jim_hi = jim.freqMHzlist[0] * 1e6, jim.freqMHzlist[-1] * 1e6
    gambit = load_gambit(root) if args.band == "L" else None
    orientation = fit_info.get("gambit_orientation", {}).get("best", 0)
    fit = split["fit"]
    x, y = np.meshgrid(margin, margin)

    def arms(k):
        f = freq[k]
        out = {
            "interp": interp_map(power, freq, fit, k),
            "scaled": model.power(x, y, f),
            "gaussian": bc.gaussian_power(x, y, f),
        }
        if jim_lo <= f <= jim_hi:
            out["jimbeam"] = bc.jimbeam_power(jim, x, y, f)
        if gambit is not None and k < 900:
            out["gambit"] = gambit_map(gambit, k, orientation)
        return out

    per_channel = []
    for name in ("interior", "edge"):
        for k in split[name]:
            for arm, m in arms(k).items():
                row = {
                    "set": name,
                    "channel": int(k),
                    "freq_hz": float(freq[k]),
                    "arm": arm,
                }
                row.update(bc.score_map(m, power[k], margin, freq[k], sigma[k]))
                per_channel.append(row)
    # decision set: interior channels inside JimBeam's table
    decision = [k for k in split["interior"] if jim_lo <= freq[k] <= jim_hi]
    summary = {}
    for label, chans in (
        ("decision", decision),
        ("interior", split["interior"]),
        ("edge", split["edge"]),
    ):
        chans = {int(k) for k in chans}
        summary[label] = {}
        for arm in ("interp", "scaled", "gaussian", "jimbeam", "gambit"):
            rows = [
                r
                for r in per_channel
                if r["arm"] == arm
                and r["channel"] in chans
                and (label != "decision" or r["set"] == "interior")
            ]
            summary[label][arm] = mean_scores(rows)
    # common set for the decision: channels where every gated arm exists
    antennas = score_antennas(
        root,
        args.band,
        model,
        jim,
        jim_lo,
        jim_hi,
        gambit,
        orientation,
        freq,
        margin,
        split,
    )
    timing = time_eval(
        model, freq[decision[len(decision) // 2]] if decision else freq[fit[0]]
    )
    out = {
        "band": args.band,
        "model_sha256": fit_info["sha256"],
        "nbytes": model.nbytes(),
        "compression_vs_stokes_i_cube": 1024 * 128 * 128 * 4 / model.nbytes(),
        "decision_channels": len(decision),
        "summary": summary,
        "antennas": antennas,
        "eval_4096_one_core_s": timing,
        "gambit_orientation": orientation,
        "per_channel": per_channel,
    }
    (root / args.band / "score.json").write_text(json.dumps(out, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != "per_channel"}, indent=1))


def score_antennas(
    root, band, model, jim, jim_lo, jim_hi, gambit, orientation, freq, margin, split
):
    product = Path(root) / band
    manifest = json.loads((product / "manifest.json").read_text())
    names = manifest["antennas_sampled"]
    channels = np.asarray(manifest["channels_sampled"])
    sampled = np.load(product / "antennas_sampled.npy", mmap_mode="r")
    average = np.load(product / "array_average_native.npy", mmap_mode="r")
    interior = {int(k) for k in split["interior"]}
    x, y = np.meshgrid(margin, margin)
    rows = []
    for c_index, k in enumerate(channels):
        if int(k) not in interior:
            continue
        f = freq[k]
        avg = bc.stokes_i_maps(np.asarray(average[:, k]))
        arms = {
            "average_holography": avg,
            "scaled": model.power(x, y, f),
            "gaussian": bc.gaussian_power(x, y, f),
        }
        if jim_lo <= f <= jim_hi:
            arms["jimbeam"] = bc.jimbeam_power(jim, x, y, f)
        if gambit is not None and k < 900:
            arms["gambit"] = gambit_map(gambit, k, orientation)
        for a_index, ant in enumerate(names):
            data = bc.stokes_i_maps(np.asarray(sampled[:, a_index, c_index]))
            for arm, m in arms.items():
                row = {"antenna": int(ant), "channel": int(k), "arm": arm}
                row.update(bc.score_map(m, data, margin, f, 1.0))
                rows.append(row)
    summary = {}
    common = {(r["antenna"], r["channel"]) for r in rows if r["arm"] == "jimbeam"}
    for arm in ("average_holography", "scaled", "gaussian", "jimbeam", "gambit"):
        sel = [
            r
            for r in rows
            if r["arm"] == arm and (r["antenna"], r["channel"]) in common
        ]
        summary[arm] = mean_scores(
            sel, keys=("msd_main", "msd_inner", "msd_full", "e99_main")
        )
    return {"antennas": names, "summary_on_jimbeam_channels": summary}


def time_eval(model, f):
    import os

    os.environ.setdefault("OMP_NUM_THREADS", "1")
    g = np.linspace(-3, 3, 4096)
    x, y = np.meshgrid(g, g)
    t = time.perf_counter()
    model.power(x, y, f)
    return time.perf_counter() - t


def cmd_orient(args):
    """JimBeam's grid orientation against the product's, on fit channels
    only (every 8th inside its table): mean inner MSD for the 8
    orientations of `gambit_power` (post hoc check, 2026-12-05)."""
    from katbeam import JimBeam

    power, freq, margin, sigma, split = prepare(args.root, args.band)
    jim = JimBeam(katbeam_name(args.band))
    lo, hi = jim.freqMHzlist[0] * 1e6, jim.freqMHzlist[-1] * 1e6
    fit = [k for k in split["fit"] if lo <= freq[k] <= hi][::8]
    x, y = np.meshgrid(margin, margin)
    out = {}
    for o in range(8):
        rows = []
        for k in fit:
            m = orient(bc.jimbeam_power(jim, x, y, freq[k]), o)
            rows.append(bc.score_map(m, power[k], margin, freq[k], sigma[k]))
        out[o] = mean_scores(rows, keys=("msd_main", "msd_inner", "msd_full"))
    print(
        json.dumps(
            {"band": args.band, "channels": len(fit), "by_orientation": out}, indent=1
        )
    )


def orient(m, o):
    if o & 1:
        m = m.T
    if o & 2:
        m = m[::-1, :]
    if o & 4:
        m = m[:, ::-1]
    return m


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("command", choices=("tune", "fit", "score", "orient"))
    p.add_argument("root")
    p.add_argument("band", choices=("L", "UHF"))
    p.add_argument("--factor", type=int, default=2)
    p.add_argument("--lam", type=float, default=1e-3)
    p.add_argument("--rounds", type=int, default=4)
    args = p.parse_args(argv)
    {"tune": cmd_tune, "fit": cmd_fit, "score": cmd_score, "orient": cmd_orient}[
        args.command
    ](args)


if __name__ == "__main__":
    main()
