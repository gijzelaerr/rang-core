# SPDX-License-Identifier: MIT
"""Test 3, the antenna phases of the calibration tables: tables.py SCRATCH OUT.json"""

import json
import sys
from pathlib import Path

import numpy as np
from rang import core_ms

S, out = Path(sys.argv[1]), Path(sys.argv[2])
res = {}
for base in ("own", "staticall"):
    for name in ("G", "B", "Gsec", "F"):
        t = core_ms.open_table(S / "base" / base / "run/calibrate" / name)
        g, f = t.getcol("CPARAM"), t.getcol("FLAG")
        scan = t.getcol("SCAN_NUMBER")
        for s in np.unique(scan):
            k = scan == s
            z = np.where(f[k], np.nan, g[k])
            with np.errstate(all="ignore"):
                z = np.nanmean(z.real, 1) + 1j * np.nanmean(z.imag, 1)
            r = {}
            for p in range(2):
                x = z[:, p][np.isfinite(z[:, p])]
                if not len(x):
                    r["XY"[p]] = {"solved": 0}
                    continue
                u = x / abs(x)
                r["XY"[p]] = {
                    "solved": len(x),
                    "median_amp": round(float(np.median(abs(x))), 3),
                    "phase_deg": np.round(np.degrees(np.angle(x)), 1).tolist(),
                    "resultant_length": round(float(abs(u.mean())), 3),
                    # one value per antenna: |sum_pq g g*| / sum |g g*|, point source
                    "pair_loss": round(
                        float((abs(u.sum()) ** 2 - len(u)) / (len(u) ** 2 - len(u))), 4
                    ),
                }
            res[f"{base}/{name}/scan{s}"] = r
            print(
                base,
                name,
                s,
                {
                    p: {i: j for i, j in v.items() if i != "phase_deg"}
                    for p, v in r.items()
                },
            )
out.write_text(json.dumps(res, indent=1) + "\n")
