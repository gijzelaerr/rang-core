# SPDX-License-Identifier: MIT
"""cubical-oracle (research/cubical-oracle.md): compare self-calibration
solutions solved on the same snapshot (same DATA, MODEL_DATA and FLAG).

    python compare.py OUT.json FREQ_MS NAME=KIND:PATH [NAME=KIND:PATH ...]

KIND is `cubical` (an npz from cubical_export.py of an f-slope database),
`qc` (a QuartiCal gain store) or `rang` (an npz from rang_sd.py). Every
solution is evaluated as per-channel diagonal gains (time bin, channel,
antenna, hand) and referenced to antenna 0 per hand (CubiCal, as CARACal runs
it, has no reference antenna; the gauge cancels in corrected parallel hands).
For each pair, over the A channels (c mod 8 in {0, 1, 2, 7}, the channels the
arms solve on) and cells valid in both: |Δφ| percentiles (deg), and per time
bin, antenna and hand a straight-line fit Δφ = a + 2π Δτ (ν − ν_mid), giving
Δτ (ps) and a (deg, the offset difference at ν_mid).
"""

import json
import sys
from pathlib import Path

import numpy as np
from casacore import tables as pt

A_MOD = (0, 1, 2, 7)


def load_cubical(path, freq):
    z = np.load(path)
    p0 = z["G__phase"]  # (dir, time, freq interval, ant, corr)
    p1 = z["G__delay"]
    mask = z["G__phase__mask"] | z["G__delay__mask"]
    p0, p1, mask = p0[0, :, 0], p1[0, :, 0], mask[0, :, 0]  # (time, ant, hand)
    x = (freq - freq.min()) / (freq.max() - freq.min())
    phase = p0[:, None] + p1[:, None] * x[None, :, None, None]
    g = np.exp(1j * phase)
    valid = np.broadcast_to(~mask.any(-1)[:, None], g.shape[:3])
    tau_ns = p1 / (2 * np.pi * (freq.max() - freq.min())) * 1e9
    return g, valid, tau_ns


def load_qc(path, freq):
    sys.path.insert(
        0, str(Path(__file__).resolve().parent.parent / "selfcal-caracal-65")
    )
    from score import read_gains

    g, valid, _, gf = read_gains(path)
    if g.shape[1] == 1:
        raise SystemExit(f"{path}: gains on one frequency; expected per channel")
    if len(gf) != len(freq) or not np.allclose(gf, freq):
        raise SystemExit(f"{path}: gain frequencies differ from the MS")
    return g, valid, None


def load_rang(path, freq):
    z = np.load(path)
    g = z["gains"]
    valid = ~np.asarray(z["flags"]).any(-1) & np.isfinite(g).all(-1)
    if g.shape[1] != len(freq):
        raise SystemExit(f"{path}: {g.shape[1]} channels, the MS has {len(freq)}")
    return g, valid, z["delays_ns"]


def referenced(g):
    r = g[:, :, :1, :]
    return g * np.conj(r) / np.abs(r)


def compare(a, b, freq, amask):
    ga, va, _ = a
    gb, vb, _ = b
    if ga.shape != gb.shape:
        raise SystemExit(f"shapes differ: {ga.shape} {gb.shape}")
    d = np.angle(referenced(ga) * np.conj(referenced(gb)))  # rad
    valid = va & vb & va[:, :, :1] & vb[:, :, :1]
    valid &= amask[None, :, None]
    sel = np.repeat(valid[..., None], 2, -1)
    ad = np.degrees(np.abs(d[sel]))
    nu = freq[amask] - 0.5 * (freq.min() + freq.max())
    taus, offs = [], []
    nt, _, na, _ = d.shape
    for t in range(nt):
        for p in range(1, na):
            ok = valid[t, amask, p]
            if ok.sum() < 3:
                continue
            for h in range(2):
                y = d[t, amask, p, h][ok]
                c1, c0 = np.polyfit(nu[ok], y, 1)
                taus.append(c1 / (2 * np.pi) * 1e12)
                offs.append(np.degrees(c0))
    taus, offs = np.abs(np.array(taus)), np.abs(np.array(offs))
    pct = lambda v: {
        k: float(np.percentile(v, q))
        for k, q in (("median", 50), ("p95", 95), ("max", 100))
    }
    return {
        "cells": int(sel.sum()), "abs_dphi_deg": pct(ad), "abs_dtau_ps": pct(taus),
        "abs_doffset_mid_deg": pct(offs), "fits": len(taus),
    }  # fmt: skip


def main(out, freq_ms, *specs):
    with pt.table(f"{freq_ms}/SPECTRAL_WINDOW", ack=False) as t:
        freq = t.getcol("CHAN_FREQ")[0]
    amask = np.isin(np.arange(len(freq)) % 8, A_MOD)
    loaders = {"cubical": load_cubical, "qc": load_qc, "rang": load_rang}
    sols, info = {}, {"freq_ms": freq_ms, "solutions": {}, "pairs": {}}
    for s in specs:
        name, rest = s.split("=", 1)
        kind, path = rest.split(":", 1)
        sols[name] = loaders[kind](path, freq)
        g, v, _ = sols[name]
        info["solutions"][name] = {"kind": kind, "path": path, "shape": list(g.shape),
                                   "valid_fraction": float(v.mean())}  # fmt: skip
    names = list(sols)
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            info["pairs"][f"{a}-{b}"] = compare(sols[a], sols[b], freq, amask)
    Path(out).write_text(json.dumps(info, indent=1))
    print(json.dumps(info["pairs"], indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:])
