# SPDX-License-Identifier: MIT
"""Issue #185, A1: gate 3a's count on m32 (research/host-185-167.md section 1).

    python a1_compare.py TRICOLOUR_MS OUT.json ARM=RANG_MS [ARM=RANG_MS ...]

FLAG of each rang arm's MS (after `rang-core flag`) against FLAG of the MS
Tricolour 0.2.1 flagged, read with python-casacore in blocks of rows. A cell
is (row, channel); it differs when any correlation does. Per arm: the totals,
rang-only and Tricolour-only cells, cells whose correlations disagree among
themselves, and the cells per (scan, baseline).
"""

import json
import sys

import numpy as np
from casacore.tables import table

BLOCK = 20000


def main():
    tms, out, *arms = sys.argv[1:]
    arms = dict(a.split("=", 1) for a in arms)
    t = table(tms, ack=False)
    n = t.nrows()
    scan, a1, a2 = (t.getcol(c) for c in ("SCAN_NUMBER", "ANTENNA1", "ANTENNA2"))
    report = {"tricolour_ms": tms, "rows": n, "arms": {}}
    tri_flagged = 0
    for arm, path in arms.items():
        r = table(path, ack=False)
        assert r.nrows() == n
        acc = {"cells": 0, "cells_differ": 0, "rang_only": 0, "tricolour_only": 0,
               "corr_partial": 0, "rang_flagged": 0, "tricolour_flagged": 0}  # fmt: skip
        by = {}
        for r0 in range(0, n, BLOCK):
            k = min(BLOCK, n - r0)
            a = r.getcol("FLAG", r0, k)
            b = t.getcol("FLAG", r0, k)
            d = (a != b).any(-1)
            ra, rb = a.any(-1), b.any(-1)
            acc["cells"] += int(d.size)
            acc["cells_differ"] += int(d.sum())
            acc["rang_only"] += int((ra & ~rb).sum())
            acc["tricolour_only"] += int((~ra & rb).sum())
            acc["corr_partial"] += int((d & ~(a != b).all(-1)).sum())
            acc["rang_flagged"] += int(ra.sum())
            acc["tricolour_flagged"] += int(rb.sum())
            for i in np.flatnonzero(d.any(-1)):
                key = f"{scan[r0 + i]} {a1[r0 + i]}-{a2[r0 + i]}"
                e = by.setdefault(key, [0, 0])
                e[0] += int((ra[i] & ~rb[i]).sum())
                e[1] += int((~ra[i] & rb[i]).sum())
        acc["by_scan_baseline"] = {
            k: {"rang_only": v[0], "tricolour_only": v[1]}
            for k, v in sorted(by.items(), key=lambda kv: -sum(kv[1]))
        }
        acc["exact"] = acc["cells_differ"] == 0
        report["arms"][arm] = acc
        tri_flagged = acc["tricolour_flagged"]
        print(arm, {k: v for k, v in acc.items() if k != "by_scan_baseline"},
              list(acc["by_scan_baseline"].items())[:5], flush=True)  # fmt: skip
    report["tricolour_flagged"] = tri_flagged
    with open(out, "w") as fh:
        json.dump(report, fh, indent=1)


if __name__ == "__main__":
    main()
