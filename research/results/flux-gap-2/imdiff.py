# SPDX-License-Identifier: MIT
"""flux-gap-2: pixel differences of two FITS images (inner 0.95 deg and whole).

    python imdiff.py A.fits B.fits [A2 B2 ...]

Prints per pair: max |A-B| and rms(A-B) over the inner 0.95 deg circle, both
also relative to max |B|, and rms(B) there (1.4826 MAD).
"""

import json
import sys

import numpy as np
from astropy.io import fits


def load(p):
    with fits.open(p) as h:
        return np.asarray(h[0].data, float).squeeze(), h[0].header


for a, b in zip(sys.argv[1::2], sys.argv[2::2]):
    A, hd = load(a)
    B, _ = load(b)
    yy, xx = np.mgrid[: A.shape[0], : A.shape[1]]
    inner = np.hypot(xx - hd["CRPIX1"] + 1, yy - hd["CRPIX2"] + 1) * abs(hd["CDELT1"]) <= 0.95
    d = (A - B)[inner]
    pk = float(np.abs(B[inner]).max())
    bb = B[inner]
    print(json.dumps({"A": a, "B": b, "max_abs_d": float(np.abs(d).max()),
                      "rms_d": float(np.sqrt(np.mean(d**2))),
                      "max_abs_d_rel_peak": float(np.abs(d).max()) / pk,
                      "robust_rms_B": float(1.4826 * np.median(np.abs(bb - np.median(bb)))),
                      "robust_rms_d": float(1.4826 * np.median(np.abs(d - np.median(d))))}))  # fmt: skip
