#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Issue #181 (research/input-flags-missing-181.md section 3): gates M0-M2.

Every field/scan group of MS through `core_flag.flag_rows` with the shipped
tricolour-default.yaml, `input_flags` set on every sum_threshold step, with
and without the injected input flags (default_rng(181): three blocks of two
adjacent channels at all times, and per baseline 5 % of dumps on all
channels). Truth: MS's sibling `<name>.rfi_mask.npz` (bit-packed `any` and
`above_5sigma`, rows in MS order).

    python meas181.py MS  -> JSON on stdout
"""

import json
import sys
import time
from importlib import resources
from pathlib import Path

import numpy as np
from rang import core_flag, core_ms


def col(t, name):
    return np.asarray(t.getcol(name))


def truth(ms, nchan):
    m = np.load(str(Path(ms).with_suffix("")) + ".rfi_mask.npz")
    unpack = lambda k: np.unpackbits(m[k], axis=1)[:, :nchan].astype(bool)
    return unpack("any"), unpack("above_5sigma")


def inject(rng, a1, a2, tidx, nchan):
    """(row, chan) input flags."""
    flags = np.zeros((a1.size, nchan), bool)
    starts = rng.choice(np.arange(0, nchan - 2, 3), 3, replace=False)
    for c in starts:
        flags[:, c : c + 2] = True
    nt = int(tidx.max()) + 1
    for p, q in sorted(set(zip(a1.tolist(), a2.tolist()))):
        bad = rng.random(nt) < 0.05
        sel = (a1 == p) & (a2 == q)
        flags[sel] |= bad[tidx[sel]][:, None]
    return flags


def strategies(mode):
    text = resources.files("rang.data").joinpath("tricolour-default.yaml").read_text()
    out = core_flag.parse_strategy(text)
    for s in out:
        if s["task"] == "sum_threshold":
            s["kwargs"]["input_flags"] = mode
    return out


def main(ms):
    t = core_ms.open_table(str(ms))
    a1, a2 = col(t, "ANTENNA1"), col(t, "ANTENNA2")
    times, field, scan = col(t, "TIME"), col(t, "FIELD_ID"), col(t, "SCAN_NUMBER")
    data = col(t, "DATA")
    nchan = data.shape[1]
    sw = core_ms.open_table(str(Path(ms) / "SPECTRAL_WINDOW"))
    chan_freq, chan_width = col(sw, "CHAN_FREQ")[0], col(sw, "CHAN_WIDTH")[0]
    pos = col(core_ms.open_table(str(Path(ms) / "ANTENNA")), "POSITION")
    corr = col(core_ms.open_table(str(Path(ms) / "POLARIZATION")), "CORR_TYPE")[0]
    t_any, t_strong = truth(ms, nchan)
    _, tidx = np.unique(times, return_inverse=True)
    rng = np.random.default_rng(181)
    injected = inject(rng, a1, a2, tidx, nchan) & (a1 != a2)[:, None]
    arms = {}
    for mode in ("values", "missing"):
        strat = strategies(mode)
        for label, inp in (("control", np.zeros_like(injected)), ("input", injected)):
            out = np.zeros((a1.size, nchan), bool)
            t0 = time.perf_counter()
            for f in np.unique(field):
                for s in np.unique(scan[field == f]):
                    rows = np.flatnonzero((field == f) & (scan == s))
                    fl = np.repeat(inp[rows][:, :, None], data.shape[2], 2)
                    r = core_flag.flag_rows(
                        data[rows], fl, a1[rows], a2[rows], times[rows], pos,
                        chan_freq, chan_width, corr, strat,
                        want_intensity=False, want_stages=False,
                    )  # fmt: skip
                    out[rows] = np.asarray(r["flags"]).any(axis=2)
            arms[f"{mode}-{label}"] = (out, time.perf_counter() - t0)
    cross = (a1 != a2)[:, None] & np.ones(nchan, bool)
    res = {"ms": str(ms), "cells": int(cross.sum()),
           "input_flagged": float(injected[cross].mean()), "arms": {}}  # fmt: skip
    for name, (out, secs) in arms.items():
        free = cross & ~injected
        rec = {
            "seconds": round(secs, 2),
            "flagged": float(out[cross].mean()),
            "new_beyond_input": int((out & ~injected & cross).sum()),
            "recall": float(
                (out & t_strong & free).sum() / max((t_strong & free).sum(), 1)
            ),
            "fpr": float((out & ~t_any & free).sum() / max((~t_any & free).sum(), 1)),
        }
        res["arms"][name] = rec
    A = res["arms"]
    ex_v = A["values-input"]["fpr"] - A["values-control"]["fpr"]
    ex_m = A["missing-input"]["fpr"] - A["missing-control"]["fpr"]
    res["gates"] = {
        "M0_control_identical": bool(np.array_equal(arms["values-control"][0],
                                                    arms["missing-control"][0])),
        "excess_values": ex_v, "excess_missing": ex_m,
        "M1_growth": bool(ex_m <= 0.5 * ex_v),
        "M2_recall": bool(A["missing-input"]["recall"] >= A["values-input"]["recall"] - 0.01),
    }  # fmt: skip
    print(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        raise SystemExit(2)
    raise SystemExit(main(sys.argv[1]))
