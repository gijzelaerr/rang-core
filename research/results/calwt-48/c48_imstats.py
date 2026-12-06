# SPDX-License-Identifier: MIT
"""calwt-48 (#48), research/calwt-48.md M and N: image checks.

    python c48_imstats.py IMG_DIR OUT.json

M: SHA-256 of every FITS of M-Wf-f<k> against M-U-f<k> (byte identity).
N: the dirty Stokes V images N-<arm>-f<k>-<nat|b05>: robust rms
(1.4826 MAD about the median) over the whole image, and the plain rms."""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from rang.core_imaging import read_fits


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main(img, out):
    img = Path(img)
    result = {"M": {}, "N": {}}
    for k in (0, 1):
        a = sorted(img.glob(f"M-Wf-f{k}-*.fits"))
        b = sorted(img.glob(f"M-U-f{k}-*.fits"))
        result["M"][f"f{k}"] = {
            "files": [p.name for p in a],
            "identical": len(a) == len(b) > 0
            and all(sha(x) == sha(y) for x, y in zip(a, b)),
        }
    for p in sorted(img.glob("N-*-dirty.fits")):
        data = np.asarray(read_fits(p)[0], np.float64).ravel()
        data = data[np.isfinite(data)]
        med = np.median(data)
        result["N"][p.name] = {
            "robust_rms_Jy": float(1.4826 * np.median(np.abs(data - med))),
            "rms_Jy": float(np.sqrt(np.mean(data**2))),
        }
    Path(out).write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:3])
