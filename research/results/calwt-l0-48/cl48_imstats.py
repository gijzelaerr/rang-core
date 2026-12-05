# SPDX-License-Identifier: MIT
"""calwt-l0-48 (#48), research/calwt-l0-48.md I: dirty Stokes V image noise.

    python cl48_imstats.py OUT.json IMAGE.fits [IMAGE.fits ...]

Per image: robust rms (1.4826 MAD about the median) and plain rms over the
inner quarter of the image (the central half in each axis), and the same
over the whole image."""

import json
import sys
from pathlib import Path

import numpy as np
from rang.core_imaging import read_fits


def stats(a):
    a = a[np.isfinite(a)].astype(np.float64)
    med = np.median(a)
    return {
        "robust_rms_Jy": float(1.4826 * np.median(np.abs(a - med))),
        "rms_Jy": float(np.sqrt(np.mean(a**2))),
        "pixels": int(a.size),
    }


def main(out, *images):
    result = {}
    for p in images:
        img = np.squeeze(np.asarray(read_fits(p)[0]))
        ny, nx = img.shape[-2:]
        inner = img[..., ny // 4 : ny - ny // 4, nx // 4 : nx - nx // 4]
        result[Path(p).name] = {"inner": stats(inner), "whole": stats(img)}
    Path(out).write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:])
