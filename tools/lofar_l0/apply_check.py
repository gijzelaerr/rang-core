# SPDX-License-Identifier: MIT
"""Apply format check (research/lofar-l0.md section 6): DP3 applycal of
snelkat's H5parm against snelkat's analytic correction V / (g_p conj(g_q)).
    apply_check.py <prepared.MS> <snelkat.h5> <applycal dump .npz> <solint> <nchan>"""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare
from snel import lofar

ms, h5, dump, solint, nchan = sys.argv[1:6]
cols = lofar.read(ms)
g, ok, _, _ = compare.gains_of(h5, cols["antennas"])
tb, fb, _ = lofar.ddecal_bins(
    cols["time"], cols["data"].shape[1], int(solint), int(nchan)
)
a1, a2 = cols["antenna1"], cols["antenna2"]
gp = g[tb[:, None], fb[None, :], a1[:, None]]  # (rows, chans, 2)
gq = g[tb[:, None], fb[None, :], a2[:, None]]
J = np.stack([gp[..., 0], gp[..., 1]], -1)
K = np.stack([gq[..., 0], gq[..., 1]], -1)
corr = np.empty(cols["data"].shape, complex)
for c, (i, j) in enumerate(((0, 0), (0, 1), (1, 0), (1, 1))):
    corr[..., c] = cols["data"][..., c] / (J[..., i] * np.conj(K[..., j]))
d = np.load(dump)
got = d["CORRECTED_DATA"].astype(complex)
use = ~d["FLAG"] & ~cols["flag"] & (np.abs(corr) > 0)
rel = np.abs(got - corr)[use] / np.abs(corr)[use]
res = {
    "cells": int(use.sum()),
    "max_rel": float(rel.max()),
    "median_rel": float(np.median(rel)),
}
res["pass"] = res["max_rel"] <= 1e-6
print(json.dumps(res))
