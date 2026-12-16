"""#399: the split MS against the native one on a row sample: shape, rows, and FLAG
equal to all-of-8 of the native FLAG; cross hands not all flagged."""

import json
import sys

import numpy as np
from casacore import tables as ct

nat, avg, out = sys.argv[1], sys.argv[2], sys.argv[3]
tn = ct.table(nat, readonly=True, ack=False)
ta = ct.table(avg, readonly=True, ack=False)
scan = ta.getcol("SCAN_NUMBER")
res = {
    "rows": [tn.nrows(), ta.nrows()],
    "shape": list(ta.getcell("DATA", 0).shape),
    "scan10_rows": int((scan == 10).sum()),
}
rng = np.random.default_rng(399)
starts = sorted(rng.choice(ta.nrows() - 200, 20, replace=False).tolist())
diff = 0
cells = 0
cross_flag = 0
cross_cells = 0
for s in starts:
    fn = tn.getcol("FLAG", s, 200)
    fa = ta.getcol("FLAG", s, 200)
    for c in ("TIME", "ANTENNA1", "ANTENNA2"):
        assert (tn.getcol(c, s, 200) == ta.getcol(c, s, 200)).all(), c
    exp = fn.reshape(200, fa.shape[1], 8, fa.shape[2]).all(axis=2)
    diff += int((exp != fa).sum())
    cells += fa.size
    cross_flag += int(fa[..., 1:3].sum())
    cross_cells += fa[..., 1:3].size
res.update(
    sample_rows=200 * len(starts),
    flag_cells_compared=cells,
    flag_cells_differing=diff,
    cross_hand_flagged_fraction=cross_flag / cross_cells,
)
with open(out, "w") as fh:
    json.dump(res, fh, indent=1)
print(json.dumps(res))
