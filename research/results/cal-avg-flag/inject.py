# SPDX-License-Identifier: MIT
"""cal-avg-flag injections (research/cal-avg-flag.md section 3): the four
morphologies of F1's `inject_mask` (narrowband, time-burst, antenna-local,
single-baseline; examples/f1_saliency.py, rang.core_injection_model), drawn
on one averaged scan at 10 sigma_b, all four in one realisation per seed
(disjoint supports), the same phasor on all four correlations (antenna-local:
conjugated on the baselines where the antenna is antenna2).
"""

import calflag as cf
import numpy as np

MORPHOLOGIES = ("narrowband", "time-burst", "antenna-local", "single-baseline")
SEEDS = (19, 20, 21)
STRENGTH = 10.0
OCCUPANCY = 0.005


def noise_sigma_rows(scan):
    """Per row, the baseline's real-component noise from parallel-hand
    consecutive-channel differences (F1's per_baseline_noise)."""
    d, f = scan["data"], scan["flag"]
    bl, _, nbl, _ = cf.cube_index(scan)
    ok = ~(f[:, 1:, :] | f[:, :-1, :])[..., [0, 3]]
    diff = (d[:, 1:] - d[:, :-1])[..., [0, 3]]
    sig = np.zeros(nbl)
    order = np.argsort(bl, kind="stable")
    edges = np.searchsorted(bl[order], np.arange(nbl + 1))
    for b in range(nbl):
        rows = order[edges[b] : edges[b + 1]]
        v = diff[rows][ok[rows]]
        if v.size < 10:
            continue
        x = np.concatenate([v.real, v.imag])
        sig[b] = 1.4826 * np.median(np.abs(x - np.median(x))) / np.sqrt(2)
    return sig[bl]


def _patch(eligible, support, nchan, rng, width=None):
    """A contiguous channel range over `support` rows holding at least half
    its target of eligible cells (F1's choice), as a cell mask."""
    target = max(1, int(OCCUPANCY * eligible.sum()))
    per_chan = eligible[support].sum(axis=0)
    if width is None:
        width = max(1, int(np.ceil(target / max(per_chan.mean(), 1))))
        width = min(width, nchan)
        need = target / 2
    else:
        need = 0.5 * width * support.sum()
    sums = np.convolve(per_chan, np.ones(width), mode="valid")
    cand = np.flatnonzero(sums >= need)
    if not len(cand):
        cand = np.array([int(np.argmax(sums))])
    first = int(rng.choice(cand))
    mask = np.zeros(eligible.shape, bool)
    mask[np.ix_(support, np.arange(first, first + width))] = True
    return mask & eligible


def inject(scan, seed, convention="f1"):
    """Returns (data with injections, {morphology: cell mask}, sigma rows).
    `convention` "f1": F1's, the same phasor on all four correlations
    (antenna-local: conjugated where the antenna is antenna2); "indep": an
    independent phase per correlation (same amplitude and jitter), so that
    Q, U and V all change."""
    rng = np.random.default_rng(seed)
    d = scan["data"]
    _nrow, nchan, _ = d.shape
    a1, a2, tm = scan["a1"], scan["a2"], scan["time"]
    cross = a1 != a2
    eligible = (~scan["flag"].any(axis=2)) & cross[:, None]
    sigma = noise_sigma_rows(scan)
    taken = np.zeros_like(eligible)
    masks = {}
    for m in MORPHOLOGIES:
        free = eligible & ~taken
        if m == "narrowband":
            mask = _patch(free, cross, nchan, rng)
        elif m == "time-burst":
            times = np.unique(tm[free.any(axis=1)])
            support = cross & (tm == rng.choice(times))
            mask = _patch(free, support, nchan, rng)
        elif m == "antenna-local":
            ants = np.unique(np.r_[a1[free.any(axis=1)], a2[free.any(axis=1)]])
            ant = int(rng.choice(ants))
            support = cross & ((a1 == ant) | (a2 == ant))
            mask = _patch(free, support, nchan, rng)
            masks["_antenna"] = ant
        else:
            nant = int(max(a1.max(), a2.max())) + 1
            key = a1.astype(np.int64) * nant + a2
            occ = np.array(
                [
                    free[key == k].mean() if cross[key == k].any() else 0
                    for k in np.unique(key)
                ]
            )
            ukey = np.unique(key)
            pick = rng.choice(ukey[occ >= np.median(occ[occ > 0])])
            support = key == pick
            mask = _patch(free, support, nchan, rng, width=8)
        masks[m] = mask
        taken |= mask
    out = d.copy()
    for m in MORPHOLOGIES:
        rows, chans = np.nonzero(masks[m])
        phase = rng.uniform(-np.pi, np.pi) + rng.normal(0, 0.15, len(rows))
        ph = np.exp(1j * phase)
        if m == "antenna-local":
            ph = np.where(a2[rows] == masks["_antenna"], ph.conj(), ph)
        amp = STRENGTH * sigma[rows]
        if convention == "f1":
            out[rows, chans, :] += (amp * ph)[:, None].astype(np.complex64)
        else:
            offset = rng.uniform(-np.pi, np.pi, out.shape[2])
            out[rows, chans, :] += (
                (amp * ph)[:, None] * np.exp(1j * offset)[None, :]
            ).astype(np.complex64)
    return out.astype(np.complex64), masks, sigma


def recall(flags, masks):
    f = flags[..., 0]
    res = {}
    tot_hit = tot = 0
    for m in MORPHOLOGIES:
        mask = masks[m]
        n = int(mask.sum())
        hit = int((f & mask).sum())
        res[m] = {"cells": n, "flagged": hit, "recall": hit / n if n else None}
        tot += n
        tot_hit += hit
    res["pooled"] = {
        "cells": tot,
        "flagged": tot_hit,
        "recall": tot_hit / tot if tot else None,
    }
    return res
