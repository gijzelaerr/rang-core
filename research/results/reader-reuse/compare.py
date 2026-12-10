# SPDX-License-Identifier: MIT
"""Compare the #439 reader-reuse arms' bench.json files and collect their timings.

`python compare.py <run root> <out.json>` (nash): for each fixture and run
tag, the branch's differences against main by `tools/dev_bench.compare`
(output hashes of every stage), the stage wall times, the flag stage's read
seconds from `phase_timer.py` and GeMClean's `seconds.read`.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.home() / "Worktrees/rang/reader-reuse/tools"))
import dev_bench

root, out = Path(sys.argv[1]), Path(sys.argv[2])


def phases(prefix):
    path = Path(f"{prefix}.phases.jsonl")
    if not path.exists():
        return {}
    recs = [json.loads(line) for line in path.read_text().splitlines() if line]
    return {r["argv"][0]: r["seconds"] for r in recs if r.get("argv")}


def gemclean_read(run):
    found = {}
    for p in sorted(run.rglob("*.json")):
        try:
            d = json.loads(p.read_text())
        except (ValueError, UnicodeDecodeError):
            continue
        secs = d.get("seconds") if isinstance(d, dict) else None
        if isinstance(secs, dict) and "read" in secs:
            found[str(p.relative_to(run))] = secs["read"]
    return found


result = {}
for main in sorted(root.glob("*-main/bench.json")):
    name = main.parent.name[: -len("-main")]
    branch = root / f"{name}-branch" / "bench.json"
    if not branch.exists():
        continue
    a, b = json.loads(main.read_text()), json.loads(branch.read_text())
    rec = {"differences": dev_bench.compare(b, a)}
    for arm, bench in (("main", a), ("branch", b)):
        prefix = root / f"{name}-{arm}"
        rec[arm] = {
            "stage_seconds": {
                s: r.get("wall_seconds", r.get("seconds"))
                for s, r in bench["stages"].items()
            },
            "phase_seconds": phases(prefix),
            "gemclean_read_seconds": gemclean_read(prefix),
            "commit": bench.get("commit"),
        }
    result[name] = rec
out.write_text(json.dumps(result, indent=1) + "\n")
print(json.dumps({k: v["differences"] for k, v in result.items()}, indent=1))
