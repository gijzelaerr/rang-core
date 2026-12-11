# SPDX-License-Identifier: MIT
"""For each branch arm, the bench.json differences rechecked key by key.

The two arms ran from two worktrees with their own builds, so a stage
summary differs in (1) the interpreter path (apply-calwt-fast-main vs
apply-calwt-fast, as in apply-overlap, issue #450), (2) `gemclean_sha256`,
the hash of each arm's own gemclean build, and (3) the raw SHA-256 that a
summary records for a JSON report that holds wall times (`*-report.json`).
For (3) the report file itself is compared with dev_bench's own `_stable`
hash. Prints every other key path that differs; [] means equal."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.home() / "Worktrees/rang/apply-calwt-fast/tools"))
import dev_bench as db

R = Path.home() / "rang-data/outputs/20261210-apply-calwt-fast"


def walk(a, b, path, out):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            walk(a.get(k), b.get(k), path + [k], out)
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            walk(x, y, path + [i], out)
    elif a != b:
        out.append(path)


def report_equal(rb, rm, name):
    fb, fm = list(rb.rglob(name)), list(rm.rglob(name))
    return (
        bool(fb)
        and len(fb) == len(fm)
        and all(
            db.file_hash(x, str(rb)) == db.file_hash(y, str(rm))
            for x, y in zip(sorted(fb), sorted(fm))
        )
    )


for arg in sys.argv[1:]:
    b, m = arg.split(":")
    diffs = json.loads((R / b / "bench.json").read_text())["differences"]
    left = []
    for d in diffs:
        stage, rel = d.split(":")[0].split("/", 1)
        pb, pm = R / b / "run" / stage / rel, R / m / "run" / stage / rel
        if pb.suffix != ".json" or not (pb.exists() and pm.exists()):
            left.append(d)
            continue
        tm = pm.read_text().replace("apply-calwt-fast-main/", "apply-calwt-fast/")
        jb = db._stable(json.loads(pb.read_text()), str(R / b))
        jm = db._stable(json.loads(tm), str(R / m))
        paths = []
        walk(jb, jm, [], paths)
        for p in paths:
            key = p[-1]
            if key == "gemclean_sha256":
                continue
            if (
                isinstance(key, str)
                and key.endswith("-report.json")
                and report_equal(R / b / "run", R / m / "run", key)
            ):
                continue
            left.append(f"{d} at {'/'.join(map(str, p))}")
    print(f"{b} vs {m}: bench differences {len(diffs)}, after the recheck {left}")
