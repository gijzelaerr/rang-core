# SPDX-License-Identifier: MIT
"""Second amendment, the oracle (WSL, Tricolour 0.2.1 installed from PyPI):
tricolour_win.py win.npz

Each sum_threshold step on the same window and the flags rang had before that step,
accumulated as Tricolour's executor does; prints the number of cells that differ from
rang's flags after the step."""

import json
import sys

import numpy as np
from tricolour.flagging import sum_threshold_flagger

z = np.load(sys.argv[1])
steps = json.loads(str(z["steps"]))
vis = z["intensity"]
names = sorted(k for k in z.files if k.startswith("after_"))
total = 0
for i, (s, name) in enumerate(zip(steps, names)):
    if s["task"] != "sum_threshold":
        continue
    before = z[names[i - 1]]
    new = sum_threshold_flagger(vis, before.copy(), **s["kwargs"]) | before
    diff = int((new != z[name]).sum())
    total += diff
    print(
        name,
        s.get("name"),
        "tricolour 184-187",
        round(float(new[..., 184:188].mean()), 4),
        "rang",
        round(float(z[name][..., 184:188].mean()), 4),
        "cells",
        new.size,
        "differ",
        diff,
    )
print("total differing cells", total)
