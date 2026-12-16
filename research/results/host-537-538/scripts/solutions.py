"""#399: per table, scan and antenna, the flagged fraction of solutions."""

import json
import sys

from casacore import tables as ct

out = {}
for name in sys.argv[2:]:
    p = f"{sys.argv[1]}/{name}"
    t = ct.table(p, ack=False)
    names = list(ct.table(p + "/ANTENNA", ack=False).getcol("NAME"))
    f = t.getcol("FLAG").reshape(t.nrows(), -1)
    a = t.getcol("ANTENNA1")
    s = t.getcol("SCAN_NUMBER")
    rec = {}
    for sc in sorted(set(s.tolist())):
        m = s == sc
        per = {
            names[i]: float(f[m & (a == i)].mean()) for i in sorted(set(a[m].tolist()))
        }
        rec[int(sc)] = {
            "intervals": int(m.sum() // max(1, len(per))),
            "all_flagged": [k for k, v in per.items() if v == 1.0],
            "partly_flagged": {k: round(v, 3) for k, v in per.items() if 0 < v < 1},
        }
    out[name] = rec
    for sc, r in rec.items():
        print(
            name,
            sc,
            "intervals",
            r["intervals"],
            "all",
            len(r["all_flagged"]),
            r["all_flagged"],
            "partly",
            r["partly_flagged"],
        )
with open("solutions.json", "w") as fh:
    json.dump(out, fh, indent=1)
