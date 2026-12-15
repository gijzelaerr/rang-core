# SPDX-License-Identifier: MIT
# Exploration for #418 (seen data, not a result): rang's linear Df solve and
# the linear/full-inverse apply on noiseless full-RIME data, D = [[1,dx],[dy,1]].
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
import test_polcal_strategies_97 as T
from rang import cal_pol


def make(dmag, pol, nant=16, nchan=4, seed=418):
    rng = np.random.default_rng(seed)
    a1, a2, t, pa = T._array(nant, ntime=24)
    nrow = len(a1)
    q, u = (0.05, 0.08) if pol else (0.0, 0.0)
    m = np.array([1 + q, u, u, 1 - q], complex)
    model = cal_pol.rotate(np.broadcast_to(m, (nrow, nchan, 4)).copy(), pa, pa)
    d = dmag * np.exp(1j * rng.uniform(-np.pi, np.pi, (nant, nchan, 2)))
    mm = model.reshape(nrow, nchan, 2, 2)
    jp, jq = T._jones(d[a1]), T._jones(d[a2])
    data = (jp @ mm @ np.conj(np.swapaxes(jq, -1, -2))).reshape(nrow, nchan, 4)
    return T._loaded(data, model, a1, a2, 8.0 * t, pa, nant, nchan), d, a1, a2, mm

def ref_truth(d, refant=0):
    d = d.copy(); z = d[refant, :, 0].copy()
    d[..., 0] -= z[None]; d[..., 1] += np.conj(z)[None]
    return d

def main():
    out = {}
    for pol in (False, True):
        for dmag in (0.02, 0.05, 0.08, 0.10):
            ld, d, a1, a2, mm = make(dmag, pol)
            for refant in (0, None) if pol else (0,):
                sol = cal_pol.df_solve(ld, refant=refant, minsnr=0.0, minblperant=1)
                got = np.transpose(sol.d[0], (1, 0, 2))  # (ant, chan, 2)
                truth = d if refant is None else ref_truth(d)
                err = np.abs(got - truth)
                # apply the solved D: linear vs full inverse, residual vs the model
                v = ld.data.reshape(mm.shape)
                jp, jq = T._jones(got[a1]), T._jones(got[a2])
                full = np.linalg.inv(jp) @ v @ np.conj(np.swapaxes(np.linalg.inv(jq), -1, -2))
                lin = v.copy()
                gp, gq = got[a1], got[a2]
                lin[..., 0, 1] = v[..., 0, 1] - gp[..., 0] * v[..., 1, 1] - np.conj(gq[..., 1]) * v[..., 0, 0]
                lin[..., 1, 0] = v[..., 1, 0] - gp[..., 1] * v[..., 0, 0] - np.conj(gq[..., 0]) * v[..., 1, 1]
                # gauge: with a refant the solved D differs from the truth by the
                # gauge; for an unpolarised source D_p D_q^H's cross hands are
                # gauge-invariant to first order only, so compare cross hands of
                # the corrected data with the model's.
                key = f"{'pol' if pol else 'unpol'} |d|={dmag} refant={refant}"
                def cross(x): return np.abs(np.stack([x[..., 0, 1] - mm[..., 0, 1], x[..., 1, 0] - mm[..., 1, 0]]))
                out[key] = {
                    "d_err_median": float(np.median(err)), "d_err_max": float(err.max()),
                    "cross_resid_linear_apply_max": float(cross(lin).max()),
                    "cross_resid_full_apply_max": float(cross(full).max()),
                    "par_resid_full_apply_max": float(np.abs(np.stack([full[..., 0, 0] - mm[..., 0, 0], full[..., 1, 1] - mm[..., 1, 1]])).max()),
                }
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
