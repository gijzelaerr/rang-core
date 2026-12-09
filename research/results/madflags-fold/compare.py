# SPDX-License-Identifier: MIT
"""madflags-fold (issue #435): main against this branch with
selfcal.solver_flags on, one run each.

    python compare.py MAIN_RUN BRANCH_RUN OUT.json

FLAG of the two run MSs (every cell; the count of flagged cells), every
file of each round's gain store (SHA-256), every FITS file of the round
and final images (data exactly, headers without DATE), and each round's
solver_flags record (cells added) and seconds from selfcal/summary.json."""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits
from casacore import tables as pt

a, b, out = (Path(p) for p in sys.argv[1:4])


def flags(ms):
    t = pt.table(str(ms), ack=False)
    n = t.nrows()
    h = hashlib.sha256()
    count = 0
    step = 20000
    for s in range(0, n, step):
        f = np.ascontiguousarray(t.getcol("FLAG", s, min(step, n - s)), bool)
        count += int(f.sum())
        h.update(f.tobytes())
    t.close()
    return h.hexdigest(), count, n


def store_files(store):
    return {
        str(f.relative_to(store)): hashlib.sha256(f.read_bytes()).hexdigest()
        for f in sorted(store.rglob("*"))
        if f.is_file()
    }


def fits_equal(x, y):
    with fits.open(x) as fa, fits.open(y) as fb:
        if len(fa) != len(fb):
            return False
        for ha, hb in zip(fa, fb):
            da, db = ha.data, hb.data
            if (da is None) != (db is None):
                return False
            if da is not None and not (
                da.dtype == db.dtype and np.array_equal(da, db, equal_nan=True)
            ):
                return False
            ka = {k: v for k, v in ha.header.items() if not k.startswith("DATE")}
            kb = {k: v for k, v in hb.header.items() if not k.startswith("DATE")}
            if ka != kb:
                return False
    return True


def rounds(run):
    s = json.loads(next((run / "out/run/selfcal").glob("summary.json")).read_text())
    return s


res = {"flag": {}, "stores": {}, "fits": {}}
fa, fb = flags(a / "run.ms"), flags(b / "run.ms")
res["flag"] = {"main": fa, "branch": fb, "equal": fa[0] == fb[0]}
sa, sb = a / "out/run/selfcal", b / "out/run/selfcal"
for store in sorted(sa.rglob("round-*/gains.qc")):
    rel = store.relative_to(sa)
    res["stores"][str(rel)] = store_files(store) == store_files(sb / rel)
for f in sorted(sa.rglob("*.fits")):
    rel = f.relative_to(sa)
    res["fits"][str(rel)] = (sb / rel).exists() and fits_equal(f, sb / rel)
for name, run in (("main", a), ("branch", b)):
    try:
        res[f"summary_{name}"] = rounds(run)
    except (StopIteration, OSError, ValueError) as e:
        res[f"summary_{name}"] = f"unread: {e}"
res["all_equal"] = (
    res["flag"]["equal"]
    and bool(res["stores"])
    and all(res["stores"].values())
    and bool(res["fits"])
    and all(res["fits"].values())
)
Path(out).write_text(json.dumps(res, indent=1, default=str))
print(
    json.dumps(
        {
            "flag": res["flag"],
            "stores": len(res["stores"]),
            "fits": len(res["fits"]),
            "all_equal": res["all_equal"],
            "differ": [
                k for d in ("stores", "fits") for k, v in res[d].items() if not v
            ],
        }
    )
)
