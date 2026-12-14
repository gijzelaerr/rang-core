"""Issue #482 (phasor recurrence): compare `rang-core lightcurve` run
directories. Usage: compare.py REFERENCE OTHER [OTHER ...]

Prints JSON: per OTHER, which files have the reference's SHA-256
(`lightcurve.json` without its `seconds` block and `ms` path), and for the
CSVs that differ the number of differing values and the largest absolute
difference per numeric column (every non-numeric cell must be equal)."""

import csv
import hashlib
import json
import sys
from pathlib import Path


def files(run):
    out = {}
    for f in sorted(p for p in run.rglob("*") if p.is_file()):
        data = f.read_bytes()
        if f.name == "lightcurve.json":
            doc = json.loads(data)
            doc.pop("seconds", None)
            doc.pop("ms", None)
            data = json.dumps(doc, sort_keys=True).encode()
        out[f.relative_to(run).as_posix()] = hashlib.sha256(data).hexdigest()
    return out


def number(cell):
    try:
        return float(cell)
    except ValueError:
        return None


def csv_diff(a, b):
    with (
        open(a, newline="", encoding="utf-8") as fa,
        open(b, newline="", encoding="utf-8") as fb,
    ):
        ra, rb = list(csv.reader(fa)), list(csv.reader(fb))
    assert len(ra) == len(rb) and ra[0] == rb[0], "shape or header differs"
    cols = {}
    for x, y in zip(ra[1:], rb[1:]):
        for name, p, q in zip(ra[0], x, y):
            if p == q:
                continue
            u, v = number(p), number(q)
            assert u is not None and v is not None, f"{name}: {p!r} against {q!r}"
            c = cols.setdefault(name, {"differing": 0, "max_abs": 0.0})
            c["differing"] += 1
            c["max_abs"] = max(c["max_abs"], abs(u - v))
    return {"rows": len(ra) - 1, "columns": cols}


ref = Path(sys.argv[1])
ref_files = files(ref)
report = {"reference": str(ref), "files": len(ref_files), "others": {}}
for other in map(Path, sys.argv[2:]):
    got = files(other)
    assert set(got) == set(ref_files), "file lists differ"
    differ = sorted(k for k in got if got[k] != ref_files[k])
    entry = {"identical": len(got) - len(differ), "differ": differ, "csv": {}}
    for name in differ:
        if name.endswith(".csv"):
            entry["csv"][name] = csv_diff(ref / name, other / name)
    report["others"][str(other)] = entry
print(json.dumps(report, indent=1))
