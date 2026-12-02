"""argv: ARM_DIR -> Gsec/F per interval, target flagged fraction after apply, GSM-band residual after flag"""

import json
import sys
from pathlib import Path

import numpy as np
from rang.core_ms import open_table
from rang.formats import caltable

o = sys.argv[1]
run = o + "/run"
d = json.loads(Path(run + "/calibrate/summary.json").read_text())
for s in d["steps"]:
    if s["name"] in ("Gsec", "F", "B", "Df"):
        print(
            s["name"],
            [
                (
                    x.get("converged_fraction"),
                    x.get("flagged_fraction"),
                    x.get("iterations"),
                )
                for x in s.get("solutions", [])
            ],
        )
for name in ("Gsec", "F"):
    ct = caltable.read(f"{run}/calibrate/{name}")
    fl = np.asarray(ct.flags)
    fid = ct.column("FIELD_ID")
    ant = ct.column("ANTENNA1")
    tm = ct.column("TIME")
    g = np.abs(np.asarray(ct.column("CPARAM")))
    for i, tt in enumerate(np.unique(tm[fid == 2])):
        r = (fid == 2) & (tm == tt)
        f2 = fl[r].reshape(r.sum(), -1)
        print(
            f"  {name} field 2 interval {i}: all-flagged {f2.all(1).sum()}, any {f2.any(1).sum()} of {r.sum()}; median |g| unflagged {np.median(g[r].reshape(r.sum(), -1)[~f2]):.3f}"
        )
t = open_table(o + "/dev-smoke.ms")
f = t.getcol("FIELD_ID")
fl = t.getcol("FLAG")
for fld in (2, 3):
    print(f"field {fld} flagged after apply: {fl[f == fld].mean():.3f}")
