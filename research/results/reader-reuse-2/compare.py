# SPDX-License-Identifier: MIT
"""Compare the reader-reuse-2 arms' bench.json files and collect their timings.

`python compare.py <run root> <out.json>` (nash): for each fixture and run
tag, each arm's differences against main by `tools/dev_bench.compare`
(output hashes of every stage), the stage wall times and peak RSS, the read
seconds from `phase_timer.py` (`read`: `core_chunks.read_rows`;
`apply_read`: `applycal._read_chunk`) and GeMClean's `seconds.read`.
After research/results/reader-reuse/compare.py.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.home() / "Worktrees/rang/reader-reuse-2/tools"))
import dev_bench

ARMS = ("main", "bool", "reuse")
root, out = Path(sys.argv[1]), Path(sys.argv[2])


def phases(prefix):
    path = Path(f"{prefix}.phases.jsonl")
    if not path.exists():
        return {}
    recs = [json.loads(line) for line in path.read_text().splitlines() if line]
    # a stage may write several records (calibrate's processes): summed
    out = {}
    for r in recs:
        if not r.get("argv"):
            continue
        stage = out.setdefault(r["argv"][0], {})
        for k, v in r["seconds"].items():
            stage[k] = round(stage.get(k, 0.0) + v, 2)
    return out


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


def peak(r):
    return r.get("max_rss_gb")


result = {}
for main in sorted(root.glob("*-main/bench.json")):
    name = main.parent.name[: -len("-main")]
    a = json.loads(main.read_text())
    rec = {"differences": {}}
    for arm in ARMS:
        path = root / f"{name}-{arm}" / "bench.json"
        if not path.exists():
            continue
        b = json.loads(path.read_text())
        if arm != "main":
            rec["differences"][arm] = dev_bench.compare(b, a)
        prefix = root / f"{name}-{arm}"
        rec[arm] = {
            "stage_seconds": {
                s: r.get("wall_seconds", r.get("seconds"))
                for s, r in b["stages"].items()
            },
            "stage_peak": {s: peak(r) for s, r in b["stages"].items()},
            "phase_seconds": phases(prefix),
            "gemclean_read_seconds": gemclean_read(prefix),
            "commit": b.get("commit"),
        }
    result[name] = rec
out.write_text(json.dumps(result, indent=1) + "\n")
print(json.dumps({k: v["differences"] for k, v in result.items()}, indent=1))
