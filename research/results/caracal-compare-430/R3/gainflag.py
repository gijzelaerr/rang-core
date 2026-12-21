# SPDX-License-Identifier: MIT
"""caracal-compare-430 R3, amendment 13.3's reported row "gains, flags, R against Q".

    python gainflag.py RUN_ROOT OUT.json

Read only. Gains: post.sh's R.npz and Q.npz (round 2), on cells valid in both, phases
relative to antenna 0. Flags: FLAG of R/run.ms and Q/run.ms after selfcal, against their
common input. Written after the gated read; decides nothing.
"""

import json
import sys

import numpy as np
from casacore.tables import table

root, out = sys.argv[1:]
q, r = (np.load(f"{root}/post/{a}.npz") for a in "QR")
gq, gr, vq, vr = q["gains"], r["gains"], q["valid"], r["valid"]
both = vq & vr & vq[:, :, :1] & vr[:, :, :1]


def referenced(g):
    return g * np.exp(-1j * np.angle(g[:, :, :1]))


d = (referenced(gr) / np.where(gq == 0, 1, referenced(gq)))[both][:, :]
d = d[np.isfinite(d).all(axis=1)]
ph = np.degrees(np.angle(d))
res = {
    "gains": {
        "valid_fraction": {"Q": float(vq.mean()), "R": float(vr.mean())},
        "valid_agree_fraction": float((vq == vr).mean()),
        "cells_compared": int(d.shape[0]),
        "amplitude_ratio_max_abs_dev": float(np.abs(np.abs(d) - 1).max()),
        "phase_deg_R_minus_Q": {
            "median_abs": float(np.median(np.abs(ph))),
            "p99_abs": float(np.percentile(np.abs(ph), 99)),
            "max_abs": float(np.abs(ph).max()),
        },
    }
}
tables = {
    "Q": table(f"{root}/Q/run.ms", ack=False),
    "R": table(f"{root}/R/run.ms", ack=False),
    "target": table(f"{root}/R/target.ms", ack=False),
}
n = tables["Q"].nrows()
count = dict.fromkeys(("Q", "R", "target", "and", "or"), 0)
cells = 0
for start in range(0, n, 50000):
    k = min(50000, n - start)
    f = {a: t.getcol("FLAG", start, k) for a, t in tables.items()}
    for a in f:
        count[a] += int(f[a].sum())
    count["and"] += int((f["Q"] & f["R"]).sum())
    count["or"] += int((f["Q"] | f["R"]).sum())
    cells += f["Q"].size
res["flags"] = {
    "cells": cells,
    "flagged_fraction": {a: count[a] / cells for a in ("target", "Q", "R")},
    "note": "target: both arms' common input before the held-out channels are flagged",
    "Q_only": (count["Q"] - count["and"]) / cells,
    "R_only": (count["R"] - count["and"]) / cells,
    "jaccard": count["and"] / count["or"],
}
with open(out, "w", newline="\n") as fh:
    fh.write(json.dumps(res, indent=1) + "\n")
print(json.dumps(res))
