"""F8 loader change (research/f8-flagger.md, 2026-12-03): what one tree's loader gives for a SARAO
training scan, as sha256 of every array, and optionally the first realisation's shard (level 70).

Usage: python loader_test.py TREE OUT.json CBID SCAN CLASS [--new] [--shard DIR] [--contiguous]
Run once per tree (old: cfb0237d, new: this branch); `--new` passes max_dumps. `--contiguous` (long
scans whose old read does not fit in memory) checks the new arrays against a plain row-range read of
DATA and FLAG and the full label unpack instead of the old loader.
"""

import argparse
import hashlib
import importlib.util
import json
import resource
import sys
from pathlib import Path
from types import SimpleNamespace

p = argparse.ArgumentParser()
p.add_argument("tree", type=Path)
p.add_argument("out", type=Path)
p.add_argument("cbid")
p.add_argument("scan", type=int)
p.add_argument("klass")
p.add_argument("--new", action="store_true")
p.add_argument("--shard", type=Path)
p.add_argument("--contiguous", action="store_true")
a = p.parse_args()
sys.path.insert(0, str(a.tree / "python"))
import numpy as np
from rang import core_ms
from rang import f5flag as f5

if not Path(f5.__file__).resolve().is_relative_to(a.tree.resolve()):
    raise SystemExit(f"rang imported from {f5.__file__}, not {a.tree}")

spec = importlib.util.spec_from_file_location("f6s", a.tree / "examples/f6_shards.py")
sh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sh)

C = Path.home() / "rang-data/outputs/dl2-data-20261119"
ms = C / f"ms/{a.cbid}/scan{a.scan:03d}.ms"
kw = {"max_dumps": sh.MAX_DUMPS} if a.new else {}
scan = f5.load_sarao(ms, a.klass, C / "labels", a.cbid, a.scan, **kw)
loaded = len(scan["times"])
scan, _ = sh.central_dumps(scan)
peak_load = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1048576


def digest(v):
    if isinstance(v, np.ndarray):
        return (
            f"{v.dtype} {v.shape} {hashlib.sha256(np.ascontiguousarray(v)).hexdigest()}"
        )
    return repr(v)


h = {k: digest(v) for k, v in scan.items() if k != "teachers"}
h |= {f"teachers.{k}": digest(v) for k, v in scan["teachers"].items()}
rec = {"rows_loaded": loaded, "rows": len(scan["times"]), "peak_load_gib": peak_load}
if a.contiguous:
    with core_ms.open_table(ms) as t:
        a1, a2 = t.getcol("ANTENNA1"), t.getcol("ANTENNA2")
        tm, fr = np.asarray(t.getcol("TIME")), np.asarray(t.getcol("FLAG_ROW"), bool)
        keep = (a1 != a2) & ~fr
        u = np.unique(tm[keep])
        lo = (len(u) - sh.MAX_DUMPS) // 2
        inside = keep & np.isin(tm, u[lo : lo + sh.MAX_DUMPS])
        r0, r1 = np.flatnonzero(inside)[[0, -1]]
        cut = inside[r0 : r1 + 1]
        n = int(r1 - r0 + 1)
        d = np.asarray(t.getcol("DATA", int(r0), n, chans=f5.SARAO_CHANS), np.complex64)
        f = np.asarray(t.getcol("FLAG", int(r0), n, chans=f5.SARAO_CHANS), bool)
        nrow = t.nrows
    ref = {
        "data": digest(d[cut]),
        "input_flags": digest(f[cut]),
        "times": digest(tm[inside]),
        "antenna1": digest(np.asarray(a1, np.int32)[inside]),
        "antenna2": digest(np.asarray(a2, np.int32)[inside]),
    }
    del d, f
    for k, v in f5.SARAO_TEACHERS.items():
        lab = C / "labels" / v / a.cbid / f"scan{a.scan:03d}"
        full = f5._unpack_labels(lab, nrow, 4096, 4, f5.SARAO_CHANS)
        ref[f"teachers.{k}"] = digest(full[inside])
        del full
    rec["contiguous_equal"] = {k: h[k] == v for k, v in ref.items()}
if a.shard:
    a.shard.mkdir(parents=True, exist_ok=True)
    (a.shard / "records").mkdir(exist_ok=True)
    te = scan["teachers"]
    recs = sh.realisations(
        "t", scan, te["T"], te["A"], SimpleNamespace(level=70, degree=1),
        a.shard, a.shard / "records", 20266501, 1, "t",
    )  # fmt: skip
    rec["shard"] = hashlib.sha256((a.shard / "t-0.npz").read_bytes()).hexdigest()
    rec["record"] = recs[0]
rec["peak_gib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1048576
rec["hashes"] = h
a.out.write_text(json.dumps(rec, indent=1))
print(json.dumps({k: v for k, v in rec.items() if k != "hashes"}))
