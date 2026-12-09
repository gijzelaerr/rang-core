# SPDX-License-Identifier: MIT
"""selfcal-madflags byte-identity with mode off (research/selfcal-madflags.md
section 3, amendment 2): this branch's cut run R against flux-gap-65's c1-R.

    python compare_ref.py NEW_OUT REF_OUT OUT.json

Per round, every file of the gain store (SHA-256), and
every FITS file of the round images and the final image (data arrays exactly,
headers without DATE). Equal means bit-equal."""

import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits

new, ref, out = (Path(p) for p in sys.argv[1:4])


def fits_equal(a, b):
    with fits.open(a) as fa, fits.open(b) as fb:
        if len(fa) != len(fb):
            return False
        for ha, hb in zip(fa, fb):
            da, db = ha.data, hb.data
            if (da is None) != (db is None):
                return False
            if da is not None and not (da.dtype == db.dtype and np.array_equal(da, db, equal_nan=True)):
                return False
            ka = {k: v for k, v in ha.header.items() if not k.startswith("DATE")}
            kb = {k: v for k, v in hb.header.items() if not k.startswith("DATE")}
            if ka != kb:
                return False
    return True


def store_files(store):
    """SHA-256 of every file of a gain store (rang writes it itself)."""
    import hashlib

    return {
        str(f.relative_to(store)): hashlib.sha256(f.read_bytes()).hexdigest()
        for f in sorted(store.rglob("*"))
        if f.is_file()
    }


def store_arrays_equal(a, b, name):
    from rang import cal_selfcal

    x, y = cal_selfcal.read_store(a, name), cal_selfcal.read_store(b, name)
    return all(np.array_equal(u, v, equal_nan=True) for u, v in zip(x, y))


res = {"stores": {}, "fits": {}}
sc_new = sorted((new / "run/selfcal").glob("*/"))
for fld in sc_new:
    if not fld.is_dir():
        continue
    rfld = ref / "run/selfcal" / fld.name
    for store in sorted(fld.glob("round-*/gains.qc")):
        rel = store.relative_to(new / "run/selfcal")
        ok = store_files(store) == store_files(ref / "run/selfcal" / rel)
        if not ok:  # report whether the arrays at least agree
            res.setdefault("store_arrays", {})[str(rel)] = store_arrays_equal(
                store, ref / "run/selfcal" / rel, "Sd"
            )
        res["stores"][str(rel)] = ok
    for f in sorted(fld.glob("*/*.fits")):
        rel = f.relative_to(new / "run/selfcal")
        other = ref / "run/selfcal" / rel
        res["fits"][str(rel)] = other.exists() and fits_equal(f, other)
res["all_equal"] = bool(res["stores"]) and all(res["stores"].values()) and bool(res["fits"]) and all(res["fits"].values())
Path(out).write_text(json.dumps(res, indent=1))
print(json.dumps({"stores": len(res["stores"]), "fits": len(res["fits"]), "all_equal": res["all_equal"],
                  "differ": [k for d in ("stores", "fits") for k, v in res[d].items() if not v]}))
