"""#538: byte comparison of the MAIN columns of the pre-#538 split of the subset (OLD),
the head's split of the subset (NEW) and the head's full split (FULL) at the subset's
rows (ROWS.npy). Raw bytes, so NaNs compare by bit pattern.

    compare.py OLD.ms NEW.ms FULL.ms ROWS.npy OUT.json"""

import hashlib
import json
import sys

import numpy as np
from casacore import tables as ct

old, new, full, rows_p, out = sys.argv[1:6]
rows = np.load(rows_p)
to = ct.table(old, ack=False)
tn = ct.table(new, ack=False)
tf = ct.table(full, ack=False)
cols = sorted(set(to.colnames()) | set(tn.colnames()))
res = {"rows": len(rows), "full_rows": tf.nrows(), "columns": {}}
# contiguous runs of `rows`
cut = np.flatnonzero(np.diff(rows) != 1) + 1
runs = [(int(r[0]), len(r)) for r in np.split(rows, cut)]
ok = True
for c in cols:
    rec = {}
    try:
        a = to.getcol(c)
        b = tn.getcol(c)
    except RuntimeError as e:  # a column with no cells written
        rec["error"] = str(e)[:120]
        res["columns"][c] = rec
        continue
    if not isinstance(a, np.ndarray):
        rec["old_eq_new"] = a == b
    else:
        rec["shape"] = list(a.shape)
        rec["old_eq_new"] = (
            a.dtype == b.dtype and a.shape == b.shape and a.tobytes() == b.tobytes()
        )
        rec["sha256_new"] = hashlib.sha256(b.tobytes()).hexdigest()[:16]
        if c in tf.colnames():
            f = np.concatenate([tf.getcol(c, s, n) for s, n in runs])
            rec["full_eq_new"] = (
                f.dtype == b.dtype and f.shape == b.shape and f.tobytes() == b.tobytes()
            )
    ok &= bool(rec["old_eq_new"]) and bool(rec.get("full_eq_new", True))
    res["columns"][c] = rec
    print(c, rec)
for name in ("SPECTRAL_WINDOW",):
    a = ct.table(f"{old}/{name}", ack=False)
    b = ct.table(f"{new}/{name}", ack=False)
    f = ct.table(f"{full}/{name}", ack=False)
    for c in ("CHAN_FREQ", "CHAN_WIDTH", "NUM_CHAN", "TOTAL_BANDWIDTH"):
        e = a.getcol(c).tobytes() == b.getcol(c).tobytes() == f.getcol(c).tobytes()
        res["columns"][f"{name}/{c}"] = {"old_eq_new_eq_full": e}
        ok &= e
res["all_equal"] = bool(ok)
print("ALL EQUAL", ok)
with open(out, "w") as fh:
    json.dump(res, fh, indent=1, default=bool)
