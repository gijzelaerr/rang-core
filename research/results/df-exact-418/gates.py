# SPDX-License-Identifier: MIT
"""Issue #418's gates E1-E4 (research/df-exact-418.md section 4), on the
exploration's generator (explore.py): |d| = 0.08, (q, u) = (0.05, 0.08),
no reference; noisy arms sigma 1e-3 per correlation, seeds 418-420.

    PYTHONPATH=python:tests python research/results/df-exact-418/gates.py
"""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import explore as E
from rang import cal_pol

T = E.T


def solve(ld, refant, exact):
    sol = cal_pol.df_solve(ld, refant=refant, minsnr=0.0, minblperant=1, exact=exact)
    return np.transpose(sol.d[0], (1, 0, 2))  # (ant, chan, 2)


def full_apply_cross(ld, got, a1, a2, mm):
    v = ld.data.reshape(mm.shape).astype(np.complex128)
    jp, jq = T._jones(got[a1]), T._jones(got[a2])
    full = np.linalg.inv(jp) @ v @ np.conj(np.swapaxes(np.linalg.inv(jq), -1, -2))
    return float(np.abs(np.stack([full[..., 0, 1] - mm[..., 0, 1],
                                  full[..., 1, 0] - mm[..., 1, 0]])).max())  # fmt: skip


out = {}
ld, d, a1, a2, mm = E.make(0.08, True)
for name, it in (("linear", 0), ("exact", cal_pol.EXACT_ITERATIONS)):
    got = solve(ld, None, it)
    out[f"noise-free {name}"] = {
        "d_err_max": float(np.abs(got - d).max()),
        "cross_resid_full_apply_max": full_apply_cross(ld, got, a1, a2, mm),
    }
out["E1"] = out["noise-free exact"]["d_err_max"] <= 1e-8
out["E2"] = out["noise-free exact"]["cross_resid_full_apply_max"] <= 1e-7
e3 = []
for seed in (418, 419, 420):
    ld, d, a1, a2, mm = E.make(0.08, True)
    rng = np.random.default_rng(seed)
    noise = 1e-3 / np.sqrt(2) * (rng.standard_normal(ld.data.shape)
                                 + 1j * rng.standard_normal(ld.data.shape))  # fmt: skip
    ld.data = (ld.data + noise).astype(ld.data.dtype)
    lin = float(np.median(np.abs(solve(ld, None, 0) - d)))
    ex = float(np.median(np.abs(solve(ld, None, cal_pol.EXACT_ITERATIONS) - d)))
    out[f"noisy seed {seed}"] = {"linear_median": lin, "exact_median": ex}
    e3.append(ex <= lin)
out["E3"] = all(e3)
ld, d, a1, a2, mm = E.make(0.08, False)
lin = solve(ld, 0, 0)
ex = solve(ld, 0, cal_pol.EXACT_ITERATIONS)
out["unpolarised max |exact - linear|"] = float(np.abs(ex - lin).max())
out["E4"] = out["unpolarised max |exact - linear|"] <= 1e-12
print(json.dumps(out, indent=1))
