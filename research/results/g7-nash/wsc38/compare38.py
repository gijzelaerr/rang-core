# SPDX-License-Identifier: MIT
"""compare38.py SCORES.json OUT.json REF A-B [A-B ...] : section 7's "the same image" per pair.

compare.py's measure, unchanged: the common-beam restored image (G7's exact residual plus the
model convolved with GD's fitted beam, read from REF-image.fits, REF being GD's run prefix), on
the inner field (central 2N/3), sigma = 1.4826 x MAD of GD's exact inner residual (label GD in
SCORES). Models are read from the paths g7_score.py was given (SCORES' "paths"). Bounds: rms
<= 0.1 sigma and largest <= 3 mJy.
"""

import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits
from scipy.signal import fftconvolve

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from compare import inner, kernel


def main():
    scores, out_p, ref, todo = Path(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4:]
    sc = json.loads(scores.read_text())
    paths = json.loads((scores.parent / "paths.json").read_text())
    h = fits.getheader(ref + "-image.fits")
    k = kernel(sc["size"], h, abs(h["CDELT1"]))
    restored = {}
    for label in sc["models"]:
        m = np.squeeze(fits.getdata(paths[label])).astype(np.float64)
        r = np.load(scores.parent / f"{label}-exact-residual.npy").astype(np.float64)
        restored[label] = inner(r + fftconvolve(m, k, mode="same"))
    sigma = sc["models"]["GD"]["inner_mad_sigma"]
    out = {"sigma_jy": sigma, "dirty_check": sc.get("dirty_check"), "pairs": {}}
    print(f"sigma {sigma * 1e3:.4f} mJy; block check {sc.get('dirty_check')}")
    print(
        "| pair | restored rms / σ | largest, mJy | ΔQ/Q | Δ inner peak, mJy | same image |"
    )
    print("| --- | ---: | ---: | ---: | ---: | --- |")
    for p in todo:
        a, b = p.split("-")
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
        out["pairs"][p] = row
        print(
            f"| {a} − {b} | {row['restored_rms_over_sigma']:.4f} "
            f"| {1e3 * row['restored_largest_jy']:.3f} | {row['dq_over_q']:.2e} "
            f"| {1e3 * row['inner_peak_change_jy']:+.3f} | {'yes' if row['same_image'] else 'NO'} |"
        )
    Path(out_p).write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
