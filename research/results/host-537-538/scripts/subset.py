"""#538 reference: a deep copy of contiguous row blocks of the native MS, two per scan
(9, 10, 11), each at least one whole dump (1,891 rows: 61 antennas, autos included,
m023 too). Rows keep their order, so subset row i is native row rows[i]; split keeps
rows 1:1 at --chanbin 8, so it is also avg.ms row rows[i].

    subset.py NATIVE.ms SUB.ms ROWS.npy"""

import sys

import numpy as np
from casacore import tables as ct

nat, sub, out = sys.argv[1:4]
BLOCK = 2000
t = ct.table(nat, ack=False)
scan = t.getcol("SCAN_NUMBER")
rng = np.random.default_rng(538)
rows = []
for s in (9, 10, 11):
    r = np.flatnonzero(scan == s)
    lo, hi = int(r[0]), int(r[-1]) + 1
    for start in sorted(rng.choice(np.arange(lo, hi - BLOCK), 2, replace=False)):
        rows.extend(range(int(start), int(start) + BLOCK))
rows = np.array(sorted(set(rows)), np.int64)
np.save(out, rows)
t.selectrows(rows.tolist()).copy(sub, deep=True)
s = ct.table(sub, ack=False)
print("subset", s.nrows(), "rows; scans", sorted(set(s.getcol("SCAN_NUMBER").tolist())))
for c in ("TIME", "ANTENNA1", "ANTENNA2"):
    assert (s.getcol(c) == t.getcol(c)[rows]).all(), c
print(
    "antennas",
    len(set(s.getcol("ANTENNA1").tolist()) | set(s.getcol("ANTENNA2").tolist())),
)
