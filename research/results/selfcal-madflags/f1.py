# SPDX-License-Identifier: MIT
"""selfcal-madflags F1 (research/selfcal-madflags.md section 3, amendments 1-2):
the A cells flagged by each arm's selfcal, against each other.

    python f1.py BASE_MS RPLUS_MS OWS_MS OUT.json

A cell is (row, channel), flagged when any correlation is. A cells: not
flagged in the base and not a held-out (B) channel (#65's prep.held_out; the
run copies have B flagged by prep.py arm, on both sides). Each arm's set is
the A cells flagged in its run MS after selfcal (cumulative, both rounds).
Jaccard = |R+ & O| / |R+ | O|; >= 0.8 "same flags", < 0.5 "different".
"""

import json
import sys
from pathlib import Path

import numpy as np
from casacore import tables as pt

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "selfcal-caracal-65"))
from prep import held_out

base, rp, ow, out = sys.argv[1:5]
tb, tr, to = (pt.table(p, ack=False) for p in (base, rp, ow))
n = tb.nrows()
assert tr.nrows() == n and to.nrows() == n
nchan = pt.table(str(Path(base) / "SPECTRAL_WINDOW"), ack=False).getcell("NUM_CHAN", 0)
b_chan = held_out(nchan)
c = dict.fromkeys(("a_cells", "r", "o", "both", "union"), 0)
per_chan = {k: np.zeros(nchan, np.int64) for k in ("r", "o", "both")}
step = 20000
for s in range(0, n, step):
    k = min(step, n - s)
    for col in ("TIME", "ANTENNA1", "ANTENNA2"):
        v = tb.getcol(col, s, k)
        assert np.array_equal(v, tr.getcol(col, s, k)) and np.array_equal(v, to.getcol(col, s, k))
    a = ~tb.getcol("FLAG", s, k).any(-1) & ~b_chan[None, :]
    r = tr.getcol("FLAG", s, k).any(-1) & a
    o = to.getcol("FLAG", s, k).any(-1) & a
    c["a_cells"] += int(a.sum())
    c["r"] += int(r.sum())
    c["o"] += int(o.sum())
    c["both"] += int((r & o).sum())
    c["union"] += int((r | o).sum())
    per_chan["r"] += r.sum(0)
    per_chan["o"] += o.sum(0)
    per_chan["both"] += (r & o).sum(0)
jac = c["both"] / c["union"] if c["union"] else float("nan")
res = {
    **c,
    "frac_r": c["r"] / c["a_cells"],
    "frac_o": c["o"] / c["a_cells"],
    "jaccard": jac,
    "reading": "same flags" if jac >= 0.8 else ("different" if jac < 0.5 else "between"),
    "base": base, "rplus": rp, "ows": ow,
    "per_channel": {k: v.tolist() for k, v in per_chan.items()},
}
Path(out).write_text(json.dumps(res, indent=1))
print(json.dumps({k: v for k, v in res.items() if k != "per_channel"}))
