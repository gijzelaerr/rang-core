"""Matched state of gate 3c on a proxy MS (e2_post.UNIT_PY's weight part):
WEIGHT_SPECTRUM renamed away, WEIGHT one in its own storage manager. FLAG is
left as the proxy holds it (both imagers read the same FLAG)."""

import json
import sys

import numpy as np
from casacore.tables import makecoldesc, table

ms, out = sys.argv[1:3]
t = table(ms, readonly=False, ack=False)
if "WEIGHT_SPECTRUM" in t.colnames():
    t.renamecol("WEIGHT_SPECTRUM", "G3S_WEIGHT_SPECTRUM")
t.renamecol("WEIGHT", "G3S_WEIGHT")
desc = t.getcoldesc("G3S_WEIGHT")
t.addcols(
    makecoldesc("WEIGHT", desc),
    {"TYPE": "StandardStMan", "NAME": "G3SUnitWeight", "SPEC": {}},
)
n = t.nrows()
t.putcol("WEIGHT", np.ones((n, t.getcell("G3S_WEIGHT", 0).shape[0]), np.float32))
rec = {"rows": n, "columns": t.colnames()}
t.close()
with open(out, "w") as fh:
    json.dump(rec, fh, indent=1)
print(json.dumps(rec))
