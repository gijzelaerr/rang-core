import glob
import json
import os
from pathlib import Path

import numpy as np
from casacore import tables as ct

R = "/home/gijs/rang-data/outputs/uhf-gate-20261126/D/1752418159.ms.rang-run"
print(sorted(os.listdir(R)))
print(sorted(os.listdir(R + "/calibrate")))
for name in ("Gsec", "F"):
    p = R + "/calibrate/" + name
    if not os.path.exists(p):
        print("no", p)
        continue
    t = ct.table(p, ack=False)
    fid = t.getcol("FIELD_ID")
    tm = t.getcol("TIME")
    fl = t.getcol("FLAG")
    g = t.getcol("CPARAM")
    sc = t.getcol("SCAN_NUMBER")
    ant = t.getcol("ANTENNA1")
    for tt in np.unique(tm):
        r = tm == tt
        bad = ant[r][fl[r].reshape(r.sum(), -1).all(1)]
        anyb = ant[r][fl[r].reshape(r.sum(), -1).any(1)]
        amp = np.abs(g[r])[~fl[r]]
        print(
            f"{name} field {np.unique(fid[r])} scan {np.unique(sc[r])}: all-flagged {len(bad)}, any {len(anyb)} of {r.sum()}; median |g| {np.median(amp) if amp.size else float('nan'):.3f}"
        )
for p in sorted(glob.glob(R + "/apply/summary.json")):
    d = json.loads(Path(p).read_text())

    def walk(x, path=""):
        if isinstance(x, dict):
            for k, v in x.items():
                if k in (
                    "cells_flagged_before",
                    "cells_flagged_after",
                    "fields",
                    "rows",
                    "flagged_fraction_before",
                    "flagged_fraction_after",
                ) and not isinstance(v, (dict,)):
                    print(
                        path + "/" + k,
                        v if not isinstance(v, list) or len(v) < 10 else v[:10],
                    )
                walk(v, path + "/" + k)
        elif isinstance(x, list):
            for i, v in enumerate(x):
                walk(v, f"{path}[{i}]")

    walk(d)
for p in (
    sorted(glob.glob(R + "/receipts/*calibrate*"))
    + sorted(glob.glob(R + "/receipts/*flag-*"))[:2]
):
    d = json.loads(Path(p).read_text())
    print(
        os.path.basename(p),
        {k: d.get(k) for k in ("version", "commit", "git", "rang_version")},
        str(d.get("software", d.get("provenance", "")))[:300],
    )
