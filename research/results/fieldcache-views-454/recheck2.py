# SPDX-License-Identifier: MIT
"""Issue #454: what recheck.py's `[]` rests on, shown directly.

Usage: python recheck2.py   (in the run root, after recheck.py)

1. dev-smoke's two differing summaries under dev_bench's `_stable` view,
   without recheck.py's venv rename: the key paths that still differ.
2. `dev_bench.file_hash` (the `_stable` hash) of every `*-report.json`
   under both arms' run directories, and whether dev_bench skips the name.
3. Cache reads of DATA and MODEL_DATA the branch profile did not serve as
   views, by number of slot runs and by whether `views()` was open
   (gatherlog's `contiguous` is False inside it).
"""

import collections
import glob
import json
import sys
from pathlib import Path

R = Path.home() / "rang-data/outputs/20261211-fieldcache-views-454"
sys.path.insert(0, str(R / "src-branch/tools"))
import dev_bench as db
from recheck import walk

root = R / "bench/dev-smoke"
for rel in ("image/summary.json", "selfcal/summary.json"):
    jb = db._stable(
        json.loads((root / "branch-1/run" / rel).read_text()), str(root / "branch-1")
    )
    jm = db._stable(
        json.loads((root / "main-1/run" / rel).read_text()), str(root / "main-1")
    )
    paths = []
    walk(jb, jm, [], paths)
    print(f"{rel}: _stable, no rename: {len(paths)} leaves differ")
    for p in paths:
        a, b = jm, jb
        for k in p:
            a, b = a[k], b[k]
        print(f"  {'/'.join(map(str, p))}: {str(a)[-40:]} | {str(b)[-40:]}")

print("UNHASHED:", sorted(db.UNHASHED))
fb = sorted((root / "branch-1/run").rglob("*-report.json"))
for x in fb:
    y = root / "main-1/run" / x.relative_to(root / "branch-1/run")
    hb, hm = (
        db.file_hash(x, str(root / "branch-1")),
        db.file_hash(y, str(root / "main-1")),
    )
    print(
        f"{x.relative_to(root / 'branch-1/run')}: _stable hash {'equal' if hb == hm else 'DIFFER'} {hb[:12]} {hm[:12]}"
    )

recs = []
for p in sorted(glob.glob(str(R / "prof/branch-1/log/gather-*.jsonl"))):
    with open(p) as f:
        recs += [json.loads(line) for line in f if line.strip()]
by = collections.defaultdict(lambda: [0, 0])
for r in recs:
    if (
        r["kind"] == "gather"
        and r["column"] in ("DATA", "MODEL_DATA")
        and not r.get("view")
    ):
        k = (
            r["column"],
            "1 run" if r["runs"] == 1 else "several runs",
            f"contiguous={r.get('contiguous')}",
            r["callers"][1] if len(r["callers"]) > 1 else "-",
        )
        by[k][0] += 1
        by[k][1] += r["bytes"]
print("DATA / MODEL_DATA cache reads not served as views (branch profile):")
for k, (n, b) in sorted(by.items()):
    print(f"  {' '.join(k)}: {n} reads, {b / 1e9:.2f} GB")
