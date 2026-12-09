# SPDX-License-Identifier: MIT
"""P-check of research/gate3c-attrib.md section 11: the dirty image of the
predicted truth (S's MODEL_DATA, GeMClean -niter 0) against M_c (*) PSF_c per
channel. The 20 brightest peaks of M (*) PSF must have the dirty image's local
maximum within 1 px and its value within 5 %.

    python pcheck.py TRUTH_DIR DIRTY_PREFIX OUT.json
"""

import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits
from scipy import ndimage

NCH, TOP, BOX = 8, 20, 3


def img(p):
    return np.squeeze(fits.getdata(p)).astype(np.float64)


def main(truth, prefix, out):
    res, ok = [], True
    for c in range(NCH):
        k = f"{c:04d}"
        m = img(Path(truth) / f"M-{k}-model.fits")
        psf, d = img(f"{prefix}-{k}-psf.fits"), img(f"{prefix}-{k}-dirty.fits")
        n = m.shape[0]
        pk = np.unravel_index(np.argmax(psf), psf.shape)
        conv = np.fft.irfft2(
            np.fft.rfft2(m) * np.fft.rfft2(np.fft.ifftshift(psf)), s=m.shape
        )
        mx = ndimage.maximum_filter(conv, size=21)
        cand = np.argwhere((conv == mx) & (conv > 0))
        cand = cand[(cand.min(1) > 40) & (cand.max(1) < n - 40)]
        cand = cand[np.argsort(-conv[tuple(cand.T)])][:TOP]
        rows = []
        for y, x in cand:
            cut = d[y - BOX : y + BOX + 1, x - BOX : x + BOX + 1]
            dy, dx = np.unravel_index(np.argmax(cut), cut.shape)
            off = float(np.hypot(dy - BOX, dx - BOX))
            ratio = float(d[y - BOX + dy, x - BOX + dx] / conv[y, x])
            rows.append({"x": int(x), "y": int(y), "offset_px": off, "ratio": ratio})
        good = all(r["offset_px"] <= 1.0 and abs(r["ratio"] - 1) <= 0.05 for r in rows)
        ok &= good
        inner = slice(n // 6, n - n // 6)
        rel = float(
            np.abs(d - conv)[inner, inner].max() / np.abs(conv[inner, inner]).max()
        )
        res.append({"channel": c, "psf_peak_pixel": [int(pk[1]), int(pk[0])], "ok": good,
                    "inner_linf_over_peak": rel, "peaks": rows})  # fmt: skip
        print(
            c,
            good,
            f"linf/peak {rel:.2e}",
            "max off",
            max(r["offset_px"] for r in rows),
            "ratio range",
            f"{min(r['ratio'] for r in rows):.4f}-{max(r['ratio'] for r in rows):.4f}",
        )
    Path(out).write_text(
        json.dumps({"ok": ok, "channels": res}, indent=1), encoding="utf-8"
    )
    print("P-check", "met" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
