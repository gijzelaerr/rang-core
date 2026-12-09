#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""df-core (issue #92): Df's changes outside B's interpolated channels
between a run without `skip_filled_b` and one with it: the channels, the
largest |dD| on cells unflagged in both, the flag changes there and the
refants. Usage: dfdiff.py OFF_DIR ON_DIR compare_92.json"""

import json
import sys
from pathlib import Path

import numpy as np
from rang.formats import caltable

a = caltable.read(sys.argv[1] + "/run/calibrate/Df")
c = caltable.read(sys.argv[2] + "/run/calibrate/Df")
m = np.array(json.loads(Path(sys.argv[3]).read_text())["mask_any"])
mask = np.zeros(a.flags.shape[1], bool)
mask[m] = True
pa, pc = a.params, c.params
fa, fc = a.flags, c.flags
d = (pa != pc) | (fa != fc)
out = d.any(axis=(0, 2)) & ~mask
print("outside-mask changed chans", np.flatnonzero(out).tolist())
ok = ~fa & ~fc
rel = np.abs(pa - pc)[ok & ~mask[None, :, None]]
nz = rel[rel > 0]
print("outside-mask |dD| max, median of non-zero, non-zero, cells:",
      rel.max(), np.median(nz) if nz.size else 0, nz.size, rel.size)  # fmt: skip
print("flag changes outside", int((fa != fc)[:, ~mask].sum()))
print("ANTENNA2", np.unique(a.main["ANTENNA2"]), np.unique(c.main["ANTENNA2"]))
