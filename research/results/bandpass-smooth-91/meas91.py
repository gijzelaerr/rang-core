#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Issue #91 (research/bandpass-smooth-91.md section 3): gates S1-S3 at
solution level.

    python meas91.py DIR  -> JSON on stdout

DIR holds `a1-full.ms` and `a1-full.rfi_mask.npz` of `simtruth_ms
generate full --seeds 20261911,20261912,20261913,20261914 --scans 1
--max-per-scan 1`. The generator writes no truth.npz with --scans, so the
truth bandpass is `simtruth.jones` of the same design and seeds (B is drawn
from the jones seed before anything time-dependent; amendment 1).
"""

import dataclasses
import json
import sys
from pathlib import Path

import numpy as np
from rang import cal_bandpass, core_ms
from rang import simtruth as st
from smooth91 import smooth_gains

SIGMAS = (0.05, 0.2)


def gaps(d, nant, nchan, rng):
    t = core_ms.open_table(str(d / "a1-full.ms"))
    a1, a2 = np.asarray(t.getcol("ANTENNA1")), np.asarray(t.getcol("ANTENNA2"))
    m = np.load(str(d / "a1-full.rfi_mask.npz"))
    strong = np.unpackbits(m["above_5sigma"], axis=1)[:, :nchan].astype(bool)
    flags = np.zeros((nchan, nant, 2), bool)
    for a in range(nant):
        rows = (a1 == a) | (a2 == a)
        flags[:, a, :] |= (strong[rows].mean(0) > 0.5)[:, None]
    for a in range(nant):
        for h in range(2):
            c0 = int(rng.integers(0, nchan - 12))
            flags[c0 : c0 + 12, a, h] = True
    return flags


def gauge_error(b, truth, ok, nu):
    """|b/truth - 1| per channel after removing a complex constant and a
    delay per antenna and hand (fitted on `ok`)."""
    r = b / truth
    err = np.full(r.shape, np.nan)
    for a in range(r.shape[1]):
        for h in range(2):
            m = ok[:, a, h] & np.isfinite(r[:, a, h])
            x = r[m, a, h]
            # delay: peak of a fine search, then a least-squares constant
            taus = np.linspace(-20e-9, 20e-9, 4001)
            score = np.abs(np.exp(-2j * np.pi * np.outer(taus, nu[m])) @ x)
            tau = taus[np.argmax(score)]
            ph = np.exp(2j * np.pi * tau * nu)
            c = np.vdot(ph[m], x) / np.vdot(ph[m], ph[m])
            err[:, a, h] = np.abs(r[:, a, h] / (c * ph) - 1)
    return err


def main(d):
    d = Path(d)
    design = dataclasses.replace(
        st.design("full"),
        seeds={"jones": 20261911, "sky": 20261912, "rfi": 20261913, "noise": 20261914},
    )
    one = np.array([0])
    jones = st.jones(design, np.array([0.0]), one + 1, one, one)
    truth = np.moveaxis(jones["bandpass"], 0, 1)  # (chan, ant, hand)
    nchan, nant, _ = truth.shape
    sw = core_ms.open_table(str(d / "a1-full.ms" / "SPECTRAL_WINDOW"))
    nu = np.asarray(sw.getcol("CHAN_FREQ"))[0]
    if not np.allclose(nu, design.freq):
        raise SystemExit("the MS's channels are not the design's")
    rng = np.random.default_rng(91)
    flags = gaps(d, nant, nchan, rng)
    const = rng.normal(1, 0.2, (nant, 2)) * np.exp(
        1j * rng.uniform(-np.pi, np.pi, (nant, 2))
    )
    tau = rng.uniform(-10e-9, 10e-9, (nant, 2))
    gauge = const[None] * np.exp(2j * np.pi * tau[None] * nu[:, None, None])
    out = {
        "nchan": nchan,
        "nant": nant,
        "gap_fraction": float(flags.mean()),
        "sigma": {},
    }
    for sigma in SIGMAS:
        noise = (
            rng.normal(size=truth.shape) + 1j * rng.normal(size=truth.shape)
        ) / np.sqrt(2)
        b = (truth * gauge * (1 + sigma * noise)).astype(np.complex64)[None]
        f = flags[None].copy()
        b[f] = 0
        arms = {
            "per_channel": (b, f),
            "fillgaps70": cal_bandpass.fill_gaps(b, f, 70),
            "poly": smooth_gains(b, f, "poly"),
            "median": smooth_gains(b, f, "median"),
        }
        ok = ~flags
        interior = np.zeros_like(flags)
        for a in range(nant):
            for h in range(2):
                idx = np.flatnonzero(ok[:, a, h])
                interior[idx[0] : idx[-1] + 1, a, h] = flags[idx[0] : idx[-1] + 1, a, h]
        rec = {}
        for name, (g, fl) in arms.items():
            e = gauge_error(g[0], truth, ok, nu)
            on = e[ok]
            gap = e[interior & ~fl[0]]
            rec[name] = {
                "median": float(np.nanmedian(on)),
                "p95": float(np.nanpercentile(on, 95)),
                "gap_p95": float(np.nanpercentile(gap, 95)) if gap.size else None,
                "gap_filled": int((interior & ~fl[0]).sum()),
            }
        pc, lin = rec["per_channel"], rec["fillgaps70"]
        for k in ("poly", "median"):
            r = rec[k]
            r["S1"] = r["median"] <= 0.7 * pc["median"]
            r["S2"] = r["p95"] <= pc["p95"]
            r["S3"] = (
                r["gap_p95"] is not None
                and lin["gap_p95"] is not None
                and r["gap_p95"] <= lin["gap_p95"]
            )
        out["sigma"][str(sigma)] = rec
    out["pass"] = {
        k: all(out["sigma"][str(s)][k][g] for s in SIGMAS for g in ("S1", "S2", "S3"))
        for k in ("poly", "median")
    }
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        raise SystemExit(2)
    raise SystemExit(main(sys.argv[1]))
