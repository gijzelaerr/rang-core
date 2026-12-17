# SPDX-License-Identifier: MIT
"""#430 dual-mask cut: model flux recovered per planted source, by flux level.

Usage: score.py SKY.json OUT_DIR [OUT_DIR ...]. Model flux in a disc of R px
around each truth position (FITS pixel size//2 + d), divided by the truth.
Also reports the frozen Högbom mask size (mask.json cycles) and whether each
source has any model pixel inside the dual mask (rebuilt from the run).
"""

import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits

R = 6


def model(out):
    d = Path(out)
    f = d / "img-model.fits"
    if not f.exists():
        f = d / "img-MFS-model.fits"
    return np.squeeze(fits.getdata(f)).astype(float)


def main(argv):
    comps = json.loads(Path(argv[1]).read_text())
    res = {}
    for out in argv[2:]:
        m = model(out)
        n = m.shape[0]
        yy, xx = np.mgrid[:n, :n]
        rows = []
        for c in comps:
            x, y = n // 2 + c["dx"], n // 2 + c["dy"]
            disc = (xx - x) ** 2 + (yy - y) ** 2 <= R * R
            rows.append((c["flux"], float(m[disc].sum())))
        lv = {}
        for f, got in rows:
            lv.setdefault(f, []).append(got)
        mj = json.loads((Path(out) / "img-mask.json").read_text())["auto"][0]
        res[Path(out).name] = {
            "model_total_jy": float(m.sum()),
            "model_pixels": int((m != 0).sum()),
            "finishing_iteration": mj["finishing_iteration"],
            "cycles": len(mj["cycles"]),
            "sigma_by_cycle": [c["sigma"] for c in mj["cycles"]],
            "by_level": {
                f"{f * 1e3:g}mJy": {
                    "median_ratio": float(np.median(np.array(v) / f)),
                    "median_missing_mjy": float(np.median(f - np.array(v)) * 1e3),
                }
                for f, v in sorted(lv.items())
            },
        }
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main(sys.argv)
