# Read-only (caracal-compare-430, 2026-12-18): per-antenna flagged share of every solution in K's R2
# crosscal tables, in solve order. usage: python k-crosscal-caltabs.py CALTABLE_DIR ANTENNA_TABLE OUT_JSON
import json
import sys

import casacore.tables as T

ctd, anttab, out = sys.argv[1:4]
names = list(T.table(anttab, ack=False).getcol("NAME"))
order = [
    "primary.K0",
    "primary.G0",
    "primary.B0",
    "primary.K1",
    "primary.G1",
    "primary.B1",
    "primary_append-0.G1",
    "secondary.K0",
    "secondary.G0",
    "secondary.K1",
    "secondary.F0",
]
res = {"names": names, "tables": {}}
for name in order:
    c = T.table(f"{ctd}/mypipelinerun-1735268787-1gc1_{name}", ack=False)
    ant, f = c.getcol("ANTENNA1"), c.getcol("FLAG")
    per = {
        names[i]: round(float(f[ant == i].mean()), 3) for i in sorted(set(ant.tolist()))
    }
    full = sorted(a for a, v in per.items() if v == 1.0)
    res["tables"][name] = {
        "rows": len(ant),
        "shape": list(f.shape[1:]),
        "fully_flagged": full,
        "per_ant": per,
    }
    print(name, "rows", len(ant), "fully flagged", len(full), full)
with open(out, "w") as fh:
    json.dump(res, fh)
