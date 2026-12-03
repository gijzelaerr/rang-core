# SPDX-License-Identifier: MIT
"""POST HOC, decides nothing: the offset arm - A0 of the sources in
posthoc-m4.json from a 2-D quadratic fit to the log of the 3 x 3 pixels about
the peak (one estimator, tried once; only sources with an M4 offset above 0.5
pixel in some arm).

    python posthoc_fit.py runs/posthoc-m4.json
"""

import json
import sys
from pathlib import Path

import numpy as np

path = Path(sys.argv[1])
d = json.loads(path.read_text())
yy, xx = (g.ravel() for g in np.mgrid[-1:2, -1:2])
DESIGN = np.stack([np.ones(9), xx, yy, xx**2, yy**2, xx * yy], 1)


def position(o):
    z = np.log(np.array(o["mJy"])[1:4, 1:4].ravel())
    c = np.linalg.lstsq(DESIGN, z, rcond=None)[0]
    step = np.linalg.solve([[2 * c[3], c[5]], [c[5], 2 * c[4]]], -c[1:3])
    return np.array(o["peak_xy"]) + step


out = {}
for ra, o in d["pixels"].items():
    p0 = position(o["A0"])
    out[ra] = {a: float(np.hypot(*(position(o[a]) - p0)))
               for a in ("A3", "A4", "A6", "Ac")}  # fmt: skip
    print(ra, {a: round(v, 3) for a, v in out[ra].items()})
d["quadratic_fit_offset_pix"] = out
path.write_text(json.dumps(d, indent=1) + "\n", newline="\n")
print("max", {a: max(v[a] for v in out.values()) for a in ("A3", "A4", "A6", "Ac")})
