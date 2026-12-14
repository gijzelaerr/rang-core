# SPDX-License-Identifier: MIT
"""caracal-compare-430: a short cut of a full-row MS for the crosscal smoke (X0).

    python cut.py SRC_MS DST_MS SCAN:NDUMPS [SCAN:NDUMPS ...]    # NDUMPS 0 = whole scan

Keeps the first NDUMPS integrations of each named scan (every column, every subtable;
a deep copy by python-casacore). Engineering only: X0's scores are not read.
"""

import json
import sys
import time

import numpy as np


def cut(src, dst, picks):
    from casacore import tables as pt

    t0 = time.time()
    t = pt.table(src, ack=False)
    sc = t.getcol("SCAN_NUMBER")
    tm = t.getcol("TIME")
    keep = np.zeros(len(sc), bool)
    for s, n in picks:
        m = sc == s
        ut = np.unique(tm[m])
        last = ut[-1] if n == 0 else ut[min(n, len(ut)) - 1]
        keep |= m & (tm <= last)
    rows = np.flatnonzero(keep)
    sel = t.selectrows(rows)
    sel.copy(dst, deep=True)
    sel.close()
    t.close()
    return {
        "src": src,
        "dst": dst,
        "picks": picks,
        "rows": len(rows),
        "seconds": round(time.time() - t0, 1),
    }


if __name__ == "__main__":
    picks = [tuple(int(v) for v in a.split(":")) for a in sys.argv[3:]]
    print(json.dumps(cut(sys.argv[1], sys.argv[2], picks)))
