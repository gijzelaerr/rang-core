# SPDX-License-Identifier: MIT
"""#383 host runs: evidence for where a clean's spread lives, from the
products `rang-core stability` already wrote (no new arms).

    python analyse383.py DIR K > DIR/analysis.json

Per run: net model flux S, S+, S-, A = sum |m|, |S|/A, components and cycles
(from run-N.log). For the base run: counts beyond +-5 sigma_MAD in the MFS
dirty and residual images against the Gaussian expectation. Source region:
base restored above 5 sigma_MAD, grown by 3 px. Over seeds: the share of the
std map's power and of sum |m_k - m_0| outside it, and the spread of the
restored flux summed in it.
"""

import json
import re
import sys
from math import erfc, sqrt
from pathlib import Path

import numpy as np
from astropy.io import fits
from scipy import ndimage


def plane(p):
    with fits.open(p) as h:
        d = np.asarray(h[0].data, dtype=np.float64)
    return d.reshape(d.shape[-2:])


def mad(x):
    x = x[np.isfinite(x)]
    return 1.4826 * float(np.median(np.abs(x - np.median(x))))


def tails(img):
    s = mad(img)
    v = img[np.isfinite(img)]
    expect = v.size * 0.5 * erfc(5 / sqrt(2))
    return {"sigma_mad": s, "rms": float(np.sqrt(np.mean(v**2))),
            "above_5": int((v > 5 * s).sum()), "below_minus_5": int((v < -5 * s).sum()),
            "gaussian_expected_each": expect, "min_sigma": float(v.min() / s),
            "max_sigma": float(v.max() / s)}


def main(d, k):
    d = Path(d)
    runs = []
    models, restored = [], []
    for n in range(k + 1):
        m = plane(d / f"run-{n}-MFS-model.fits")
        r = plane(d / f"run-{n}-MFS-image.fits")
        models.append(m)
        restored.append(r)
        log = (d / f"run-{n}.log").read_text()
        j = re.search(r"joined: (\d+) components, (\d+) major cycles", log)
        cyc = re.findall(r"gemclean cycle (\d+): peak ([\d.e+-]+), threshold ([\d.e+-]+), (\d+) components", log)
        S, A = float(m.sum()), float(np.abs(m).sum())
        runs.append({"run": n, "S": S, "S_plus": float(m[m > 0].sum()),
                     "S_minus": float(m[m < 0].sum()), "A": A, "abs_S_over_A": abs(S) / A if A else None,
                     "components": int(j.group(1)) if j else None,
                     "major_cycles": int(j.group(2)) if j else None,
                     "cycles": [{"cycle": int(c), "peak": float(p), "threshold": float(t), "components": int(q)}
                                for c, p, t, q in cyc]})
    res0 = plane(d / "run-0-MFS-residual.fits")
    dirty0 = plane(d / "run-0-MFS-dirty.fits")
    s0 = mad(res0)
    region = ndimage.binary_dilation(np.nan_to_num(restored[0]) > 5 * s0, iterations=3)
    std = np.array(restored).std(axis=0)
    diffs = [np.abs(m - models[0]) for m in models[1:]]
    out_share = [float(x[~region].sum() / x.sum()) if x.sum() else None for x in diffs]
    rflux = [float(r[region].sum()) for r in restored]
    rdiff = [float(np.nanmax(np.abs(r - restored[0])) / s0) for r in restored[1:]]
    first_cycle = [r["cycles"][0]["components"] if r["cycles"] else None for r in runs]
    S = np.array([r["S"] for r in runs])
    return {
        "dir": str(d), "k": k,
        "runs": runs,
        "S_std_over_abs_base": float(S.std() / abs(S[0])),
        "S_std_over_mean_A": float(S.std() / np.mean([r["A"] for r in runs])),
        "first_cycle_components": first_cycle,
        "residual_base": tails(res0),
        "dirty_base": tails(dirty0),
        "source_region_pixels": int(region.sum()),
        "std_power_outside_region": float((std[~region] ** 2).sum() / (std ** 2).sum()),
        "model_absdiff_over_A0": [float(x.sum() / runs[0]["A"]) for x in diffs],
        "model_absdiff_outside_region": out_share,
        "region_restored_flux_sum": rflux,
        "region_restored_flux_std_over_mean": float(np.std(rflux) / abs(np.mean(rflux))) if np.mean(rflux) else None,
        "restored_max_absdiff_sigma": rdiff,
    }


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1], int(sys.argv[2])), indent=1))
