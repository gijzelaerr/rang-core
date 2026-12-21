# SPDX-License-Identifier: MIT
"""L0 comparison (research/lofar-l0.md section 6): snelkat's and DDECal's
solutions on the same prepared MS, from the two H5parms and the MS's DATA,
MODEL_DATA, WEIGHT_SPECTRUM and FLAG, never from solver logs.

    python compare.py <prepared.MS> <snelkat.h5> <ddecal.h5> <solint> <nchan> [--json out.json]

Gauge: per cell and hand, r_p = g_rang,p / g_dd,p aligned by one phase
phi = arg(sum_p w_p r_p) (w_p the station's summed weight in the cell);
errors are arg(r_p exp(-i phi)) and |r_p| - 1. Cost per cell: sum of
w |V - g_p M conj(g_q)|^2 over parallel hands of rows whose two stations
both have solutions on both sides (off-diagonal terms do not depend on
diagonal gains with a diagonal model and are left out).
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python"))
from snel import lofar
from snel.formats import h5parm

ORDER = ("time", "freq", "ant", "pol")


def gains_of(path, antennas):
    """(gains (t, f, a, 2) complex, ok (t, f, a, 2) bool, times, freqs) from
    an H5parm's sol000 amplitude000 (optional) and phase000; antennas in
    the MS's order, by name; a soltab without pol is scalar."""
    ss = h5parm.read(path)["sol000"]
    out = {}
    for name in ("amplitude000", "phase000"):
        if name not in ss.soltabs:
            continue
        st = ss.soltabs[name]
        val, w = np.asarray(st.val, float), np.asarray(st.weight, float)
        ax = list(st.axes)
        if "dir" in ax:
            i = ax.index("dir")
            val, w = np.take(val, 0, axis=i), np.take(w, 0, axis=i)
            ax.pop(i)
        if "pol" not in ax:
            val, w = np.stack([val, val], -1), np.stack([w, w], -1)
            ax.append("pol")
        perm = [ax.index(a) for a in ORDER]
        val, w = np.transpose(val, perm), np.transpose(w, perm)
        names = [str(a) for a in st.axis_values["ant"]]
        idx = [names.index(a) for a in antennas]
        out[name] = (val[:, :, idx], w[:, :, idx])
        times, freqs = (
            np.asarray(st.axis_values["time"]),
            np.asarray(st.axis_values["freq"]),
        )
    ph, wph = out["phase000"]
    amp, wamp = out.get("amplitude000", (np.ones_like(ph), np.ones_like(wph)))
    ok = (wph > 0) & (wamp > 0) & np.isfinite(ph) & np.isfinite(amp)
    g = np.where(ok, np.nan_to_num(amp) * np.exp(1j * np.nan_to_num(ph)), 1.0)
    return g, ok, times, freqs


def compare(ms, rang_h5, dd_h5, solint, nchan, cols=None):
    cols = cols or lofar.read(ms)
    ant = cols["antennas"]
    nant = len(ant)
    gr, okr, tr, fr = gains_of(rang_h5, ant)
    gd, okd, td, fd = gains_of(dd_h5, ant)
    if gr.shape != gd.shape:
        raise ValueError(f"solution shapes differ: snelkat {gr.shape}, DDECal {gd.shape}")
    axis_err = {
        "time_s": float(np.abs(tr - td).max()),
        "freq_hz": float(np.abs(fr - fd).max()),
    }
    nch = cols["data"].shape[1]
    tb, fb, _ = lofar.ddecal_bins(cols["time"], nch, solint, nchan)
    a1, a2 = cols["antenna1"], cols["antenna2"]
    V, M = cols["data"][..., [0, 3]], cols["model"][..., [0, 3]]
    bad = ~(np.isfinite(V) & np.isfinite(M))  # Dysco leaves NaN in flagged cells
    W = np.where(
        cols["flag"][..., [0, 3]], 0.0, cols["weight"][..., [0, 3]].astype(float)
    )
    W[cols["flag_row"] | (a1 == a2)] = 0.0
    W[bad] = 0.0
    V, M = np.where(bad, 0, V), np.where(bad, 0, M)
    both = okr & okd
    ntime, nfreq = gr.shape[:2]
    cost_r = np.full((ntime, nfreq), np.nan)
    cost_d = np.full((ntime, nfreq), np.nan)
    ph_err, amp_err = [], []
    excluded = 0
    for t in range(ntime):
        rows = np.nonzero(tb == t)[0]
        for f in range(nfreq):
            ch = np.nonzero(fb == f)[0]
            w = W[np.ix_(rows, ch)]
            v, m = V[np.ix_(rows, ch)], M[np.ix_(rows, ch)]
            p, q = a1[rows], a2[rows]
            okc = both[t, f]  # (ant, hand)
            rowok = okc[p] & okc[q]  # (rows, hand)
            w = w * rowok[:, None, :]
            if not (w > 0).any():
                excluded += 1
                continue
            for g, store in ((gr, cost_r), (gd, cost_d)):
                gp, gq = g[t, f][p], g[t, f][q]
                res = v - gp[:, None, :] * m * np.conj(gq)[:, None, :]
                store[t, f] = float((w * np.abs(res) ** 2).sum())
            # station weight: summed weight of its baselines in the cell, per hand
            sw = np.zeros((nant, 2))
            np.add.at(sw, p, w.sum(1))
            np.add.at(sw, q, w.sum(1))
            for h in range(2):
                use = okc[:, h] & (sw[:, h] > 0)
                if use.sum() < 2:
                    continue
                r = gr[t, f, use, h] / gd[t, f, use, h]
                phi = np.angle((sw[use, h] * r).sum())
                ph_err.append(np.degrees(np.angle(r * np.exp(-1j * phi))))
                amp_err.append(np.abs(r) - 1.0)
    ph_err = np.abs(np.concatenate(ph_err)) if ph_err else np.array([np.nan])
    amp_err = np.abs(np.concatenate(amp_err)) if amp_err else np.array([np.nan])
    rel = cost_r / cost_d - 1.0
    fin = np.isfinite(rel)
    worse = fin & (rel > 1e-3)
    better = fin & (rel < -1e-3)
    return {
        "ms": str(ms),
        "rang": str(rang_h5),
        "ddecal": str(dd_h5),
        "solint": solint,
        "nchan": nchan,
        "cells": int(ntime * nfreq),
        "cells_excluded": int(excluded),
        "solutions_flagged": {"rang": int((~okr).sum()), "ddecal": int((~okd).sum())},
        "axis_error": axis_err,
        "cost_rel_max": float(np.nanmax(rel)),
        "cost_rel_min": float(np.nanmin(rel)),
        "cost_cells_rang_worse": [
            [int(t), int(f), cost_r[t, f], cost_d[t, f]]
            for t, f in zip(*np.nonzero(worse))
        ],
        "cost_cells_ddecal_worse": int(better.sum()),
        "phase_err_deg": {
            "n": int(ph_err.size),
            "median": float(np.median(ph_err)),
            "p95": float(np.percentile(ph_err, 95)),
            "max": float(ph_err.max()),
        },
        "amp_err": {
            "median": float(np.median(amp_err)),
            "p95": float(np.percentile(amp_err, 95)),
            "max": float(amp_err.max()),
        },
    }


def verdict(r, amplitude):
    rows = {
        "cost": not r["cost_cells_rang_worse"],
        "phase_median": r["phase_err_deg"]["median"] <= 0.5,
        "phase_p95": r["phase_err_deg"]["p95"] <= 2.0,
    }
    if amplitude:
        rows["amp_median"] = r["amp_err"]["median"] <= 1e-3
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ms")
    ap.add_argument("rang_h5")
    ap.add_argument("dd_h5")
    ap.add_argument("solint", type=int)
    ap.add_argument("nchan", type=int)
    ap.add_argument("--amplitude", action="store_true")
    ap.add_argument("--json")
    a = ap.parse_args()
    r = compare(a.ms, a.rang_h5, a.dd_h5, a.solint, a.nchan)
    r["verdict"] = verdict(r, a.amplitude)
    text = json.dumps(r, indent=1)
    if a.json:
        Path(a.json).write_text(text)
    print(text)


if __name__ == "__main__":
    main()
