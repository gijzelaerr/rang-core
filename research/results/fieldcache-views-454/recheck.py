# SPDX-License-Identifier: MIT
"""Issue #454: the dev-smoke bench.json differences rechecked key by key.

Usage: python recheck.py <fixture> <branch run> <main run>   (in the run root)

Both arms run one wheel from two venvs (`venv-main`, `venv-branch`), so a
stage summary differs in the interpreter path. Each summary is compared
under dev_bench's `_stable` view with main's venv path written as the
branch's; a `*-report.json` hash leaf that still differed would be settled
by the report files' own `_stable` hashes (none did: recheck2.py shows the
leaves and the report hashes). Prints every other key path that differs;
[] means equal. After research/results/apply-calwt-fast/recheck.py.
"""

import json
import sys
from pathlib import Path

R = Path.home() / "rang-data/outputs/20261211-fieldcache-views-454"
sys.path.insert(0, str(R / "src-branch/tools"))
import dev_bench as db


def walk(a, b, path, out):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            walk(a.get(k), b.get(k), [*path, k], out)
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            walk(x, y, [*path, i], out)
    elif a != b:
        out.append(path)


def report_equal(rb, rm, name):
    fb, fm = sorted(rb.rglob(name)), sorted(rm.rglob(name))
    same_places = [p.relative_to(rb) for p in fb] == [p.relative_to(rm) for p in fm]
    return (
        bool(fb)
        and same_places
        and all(
            db.file_hash(x, str(rb.parent)) == db.file_hash(y, str(rm.parent))
            for x, y in zip(fb, fm)
        )
    )


def main(fixture, b, m):
    root = R / "bench" / fixture
    diffs = json.loads((root / b / "bench.json").read_text())["differences"]
    left = []
    for d in diffs:
        stage, rel = d.split(":")[0].split("/", 1)
        pb, pm = root / b / "run" / stage / rel, root / m / "run" / stage / rel
        if pb.suffix != ".json" or not (pb.exists() and pm.exists()):
            left.append(d)
            continue
        tm = pm.read_text().replace("/venv-main/", "/venv-branch/")
        jb = db._stable(json.loads(pb.read_text()), str(root / b))
        jm = db._stable(json.loads(tm), str(root / m))
        paths = []
        walk(jb, jm, [], paths)
        for p in paths:
            key = p[-1]
            if (
                isinstance(key, str)
                and key.endswith("-report.json")
                and report_equal(root / b / "run", root / m / "run", key)
            ):
                print(
                    f"  {d.split(':')[0]} at {'/'.join(map(str, p))}: report files equal (_stable)"
                )
                continue
            left.append(f"{d} at {'/'.join(map(str, p))}")
    print(
        f"{fixture} {b} vs {m}: bench differences {len(diffs)}, after the recheck {left}"
    )


if __name__ == "__main__":
    main(*sys.argv[1:4])
