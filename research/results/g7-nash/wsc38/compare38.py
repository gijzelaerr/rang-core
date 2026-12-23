# SPDX-License-Identifier: MIT
"""compare38.py SCORES.json OUT.json : section 7's "the same image" for 3.8 against 3.7 (step 1).

compare.py's measure, unchanged (common-beam restored image: G7's exact residual plus the model
convolved with GD's fitted beam; inner field, central 2N/3; sigma = 1.4826 x MAD of GD's exact
inner residual), for the pairs WN38-WN37 and WM38-WM37 (pair 1's models), with each arm against
GD beside. Bounds: rms <= 0.1 sigma and largest <= 3 mJy.
"""

import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits
from scipy.signal import fftconvolve

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from compare import inner, kernel

MODELS = {
    "GD": "ref/runs/GD-j16-r1/g",
    "WN37": "v37/runs/WN-j16-r1/w",
    "WN38": "v38/runs/WN-j16-r1/w",
    "WM37": "v37/runs/WM-j16-r1/w",
    "WM38": "v38/runs/WM-j16-r1/w",
}
ROOT = Path("/home/gijs/rang-data/outputs/20261223-wsc38/g7")


def main():
    scores = Path(sys.argv[1])
    sc = json.loads(scores.read_text())
    h = fits.getheader(ROOT / (MODELS["GD"] + "-image.fits"))
    k = kernel(sc["size"], h, abs(h["CDELT1"]))
    restored = {}
    for label in sc["models"]:
        m = np.squeeze(fits.getdata(ROOT / (MODELS[label] + "-model.fits")))
        r = np.load(scores.parent / f"{label}-exact-residual.npy").astype(np.float64)
        restored[label] = inner(r + fftconvolve(m.astype(np.float64), k, mode="same"))
    sigma = sc["models"]["GD"]["inner_mad_sigma"]
    out = {"sigma_jy": sigma, "dirty_check": sc.get("dirty_check"), "pairs": {}}
    print(f"sigma {sigma * 1e3:.4f} mJy; block check {sc.get('dirty_check')}")
    print(
        "| pair | restored rms / σ | largest, mJy | ΔQ/Q | Δ inner peak, mJy | the same image |"
    )
    print("| --- | ---: | ---: | ---: | ---: | --- |")
    todo = [("WN38", "WN37"), ("WM38", "WM37")]
    todo += [(a, "GD") for a in ("WN37", "WN38", "WM37", "WM38")]
    for a, b in todo:
        d = restored[a] - restored[b]
        A, B = sc["models"][a], sc["models"][b]
        row = {
            "restored_rms_over_sigma": float(np.sqrt(np.mean(d**2)) / sigma),
            "restored_largest_jy": float(np.abs(d).max()),
            "dq_over_q": (A["q"] - B["q"]) / B["q"],
            "inner_peak_change_jy": A["inner_peak"] - B["inner_peak"],
        }
        row["same_image"] = (
            row["restored_rms_over_sigma"] <= 0.1 and row["restored_largest_jy"] <= 3e-3
        )
        out["pairs"][f"{a}-{b}"] = row
        print(
            f"| {a} − {b} | {row['restored_rms_over_sigma']:.4f} "
            f"| {1e3 * row['restored_largest_jy']:.3f} | {row['dq_over_q']:.2e} "
            f"| {1e3 * row['inner_peak_change_jy']:+.3f} | {'yes' if row['same_image'] else 'NO'} |"
        )
    Path(sys.argv[2]).write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
