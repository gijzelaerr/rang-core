# SPDX-License-Identifier: MIT
"""Truth sky of research/gate3c-attrib.md section 11: per channel
M_c = (G_c + (W1_c + W2_c) / 2) / 2 from E2-N's 3c model images, cropped to
the central 3072^2 of the 6144^2 x 2" grid and re-headed to the simulated
MS's phase centre, written as OUT/M-000c-model.fits for WSClean -predict.

    python mksky.py IN_DIR MS OUT_DIR
"""

import json
import math
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits
from rang import core_ms

N, NOUT, NCH = 6144, 3072, 8
LO = (N - NOUT) // 2  # 1536


def phase_centre(ms):
    with core_ms.open_table(f"{ms}/FIELD") as t:
        d = np.asarray(t.getcol("PHASE_DIR")).reshape(-1)
    ra, dec = math.degrees(d[0]), math.degrees(d[1])
    return ra if ra <= 180 else ra - 360, dec


def main(in_dir, ms, out_dir):
    ind, out = Path(in_dir), Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    ra, dec = phase_centre(ms)
    rec = {"phase_centre_deg": [ra, dec], "channels": []}
    for c in range(NCH):
        k = f"{c:04d}"
        g = fits.getdata(ind / "G" / f"image-{k}-model.fits").astype(np.float64)
        w1, h = fits.getdata(
            ind / "W1" / f"ASKAPJ1745-clean-{k}-model.fits", header=True
        )
        w2 = fits.getdata(ind / "W2" / f"ASKAPJ1745-clean-{k}-model.fits")
        m = 0.5 * (g + 0.5 * (w1.astype(np.float64) + w2))
        crop = m[..., LO : LO + NOUT, LO : LO + NOUT].astype(np.float32)
        h["NAXIS1"] = h["NAXIS2"] = NOUT
        h["CRPIX1"] = h["CRPIX2"] = NOUT // 2 + 1
        h["CRVAL1"], h["CRVAL2"] = ra, dec
        h["OBJECT"] = "gate3c-sim truth"
        fits.writeto(out / f"M-{k}-model.fits", crop, h, overwrite=True)
        nz = crop != 0
        rec["channels"].append({
            "freq_hz": float(h["CRVAL3"]), "nonzero_pixels": int(nz.sum()),
            "flux_jy": float(crop.sum()), "positive_jy": float(crop[crop > 0].sum()),
            "full_6144_flux_jy": float(m.sum())})  # fmt: skip
    (out / "truth.json").write_text(json.dumps(rec, indent=1), encoding="utf-8")
    print(json.dumps(rec))


if __name__ == "__main__":
    main(*sys.argv[1:])
