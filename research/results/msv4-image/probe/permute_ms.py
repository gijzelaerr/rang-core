"""Probe (msv4-image, before the freeze): copy an MS and rewrite its main
table's rows in the store's order: time-major, then (ANTENNA1, ANTENNA2),
stable. MSv2 side only; no store is read."""
import shutil, sys, json
import numpy as np
from rang import core_ms_write as w

src, dst = sys.argv[1], sys.argv[2]
shutil.copytree(src, dst)
t = w.open_table(dst, readonly=False)
time = t.getcol("TIME"); a1 = t.getcol("ANTENNA1"); a2 = t.getcol("ANTENNA2")
order = np.lexsort((a2, a1, time))
moved = int((order != np.arange(len(order))).sum())
for name in t.colnames():
    if name == "FLAG_CATEGORY":
        continue
    try:
        v = t.getcol(name)
    except Exception as exc:
        print("skip", name, exc); continue
    t.putcol(name, np.ascontiguousarray(v[order]))
t.close()
print(json.dumps({"rows": len(order), "moved": moved}))
