# SPDX-License-Identifier: MIT
"""P10's D-size data: check a copy of the dev-img-3k fixture against its
manifest, then cut its first seconds (research/p10-fourier-minor.md, section 7).

    dsize_cut.py FIXTURE_DIR OUT_MS RECORD.json [--seconds 300]

The fixture is opened read only. The cut keeps CORRECTED_DATA, FLAG,
WEIGHT_SPECTRUM, WEIGHT, SIGMA and the small columns, unchanged, and the
subtables as they are; DATA is left out (not imaged). Every column is hashed
as tools/dev_fixtures.py does (SHA-256 of the values in row order): the copy
against the manifest, and the cut read back against what was read."""

import argparse
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np

from rang import core_ms, core_ms_write

p = argparse.ArgumentParser()
p.add_argument("fixture", type=Path)
p.add_argument("out", type=Path)
p.add_argument("record", type=Path)
p.add_argument("--seconds", type=float, default=300.0)
a = p.parse_args()
CHUNK = 4032
manifest = json.loads((a.fixture / "manifest.json").read_text())
src_ms = a.fixture / f"{manifest['name']}.ms"
if a.out.exists():
    sys.exit(f"{a.out} exists")


def blocks(table, column, nrow):
    for s in range(0, nrow, CHUNK):
        yield s, np.ascontiguousarray(table.getcol(column, s, min(CHUNK, nrow - s)))


def digest(table, column, nrow):
    h = hashlib.sha256()
    for _, v in blocks(table, column, nrow):
        h.update(v.tobytes())
    return h.hexdigest()


t0 = time.time()
src = core_ms.open_table(src_ms)
bad = []
for c, want in manifest["column_sha256"].items():
    got = digest(src, c, manifest["rows"])
    if got != want:
        bad.append(c)
    print(f"{'ok ' if got == want else 'BAD'} {c} {got}", flush=True)
if bad:
    sys.exit(f"columns differ from the manifest: {bad}")
verify_s = time.time() - t0

# The fixture's rows are one scan in source order: the cut is its first rows.
tm = src.getcol("TIME", 0, manifest["rows"])
inside = tm < tm.min() + a.seconds - 1e-3
n = int(inside.sum())
if not inside[:n].all():
    sys.exit("the first seconds are not the first rows")

nchan, ncorr = manifest["channels"], manifest["correlations"]
# The imaged column, when the fixture has one beside DATA.
image = "CORRECTED_DATA" if "CORRECTED_DATA" in manifest["column_sha256"] else "DATA"
cube = {image: (0j, "complex"), "FLAG": (False, "boolean")}
cube["WEIGHT_SPECTRUM"] = (0.0, "float")
desc = [
    core_ms_write.makearrcoldesc(c, v, shape=[nchan, ncorr], valuetype=t)
    for c, (v, t) in cube.items()
]
desc += [
    core_ms_write.makearrcoldesc(c, 0.0, shape=[ncorr], valuetype="float")
    for c in ("WEIGHT", "SIGMA")
]
dminfo = {
    f"*{i + 1}": {
        "TYPE": "TiledColumnStMan",
        "NAME": f"Tiled_{c}",
        "COLUMNS": [c],
        "SPEC": {"DEFAULTTILESHAPE": [ncorr, 64, 64]},
    }
    for i, c in enumerate(cube)
}
columns = [c for c in manifest["column_sha256"] if c == image or c != "DATA"]
dst = core_ms_write.default_ms(str(a.out), desc, dminfo)
dst.addrows(n)
hashes = {}
for c in columns:
    h = hashlib.sha256()
    for s, v in blocks(src, c, n):
        dst.putcol(c, v, s, len(v))
        h.update(v.tobytes())
    dst.flush()
    hashes[c] = h.hexdigest()
dst.close()
# The subtables that default_ms made, whole from the fixture.
copied = []
for d in sorted(q for q in a.out.iterdir() if q.is_dir()):
    if (src_ms / d.name).is_dir():
        shutil.rmtree(d)
        shutil.copytree(src_ms / d.name, d)
        copied.append(d.name)

cut = core_ms.open_table(a.out)
back = {c: digest(cut, c, n) for c in columns}
if back != hashes:
    sys.exit(f"read back differs: {[c for c in columns if back[c] != hashes[c]]}")
record = {
    "fixture": manifest["name"],
    "fixture_columns_equal_manifest": True,
    "seconds_cut": a.seconds,
    "rows": n,
    "channels": nchan,
    "time_first_last": [float(tm[:n].min()), float(tm[:n].max())],
    "integrations": len(np.unique(tm[:n])),
    "flagged_fraction": sum(int(v.sum()) for _, v in blocks(cut, "FLAG", n))
    / (n * nchan * ncorr),
    "column_sha256": hashes,
    "subtables_copied": copied,
    "verify_seconds": round(verify_s, 1),
    "total_seconds": round(time.time() - t0, 1),
}
a.record.write_text(json.dumps(record, indent=1) + "\n")
print(json.dumps({k: v for k, v in record.items() if k != "column_sha256"}))
