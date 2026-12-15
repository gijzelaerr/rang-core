# SPDX-License-Identifier: MIT
"""Collect the #462 dev-smoke stage pair (glacier).

`python compare_stages.py <runs dir> <tag> <out.json>`: for the `off` and
`on` arms of `stage_pair.ps1`, the stage walls from `bench.json`, the read
seconds from `phase_timer.py` (`read`: `core_chunks.read_rows`, the flag
stage's block reads; `apply_read`: `applycal._read_chunk`), GeMClean's
`seconds.read` from the image stage's reports, and the `on` arm's
differences from the `off` arm by `tools/dev_bench.compare` (every output
hash of every stage).
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
import dev_bench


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
            found[p.relative_to(run).as_posix()] = secs["read"]
    return found


def main(argv):
    root, tag, out = Path(argv[1]), argv[2], Path(argv[3])
    benches = {}
    result = {"tag": tag}
    for arm in ("off", "on"):
        prefix = root / f"{tag}-{arm}"
        bench = json.loads((prefix / "bench.json").read_text())
        benches[arm] = bench
        result[arm] = {
            "env": bench["env"],
            "rang_commit": bench.get("rang_commit"),
            "date": bench["date"],
            "stage_seconds": {s: r["seconds"] for s, r in bench["stages"].items()},
            "stage_rc": {s: r["rc"] for s, r in bench["stages"].items()},
            "phase_seconds": phases(prefix),
            "gemclean_read_seconds": gemclean_read(prefix / "run"),
        }
    result["differences"] = dev_bench.compare(benches["on"], benches["off"])
    out.write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result, indent=1))
    return 0 if not result["differences"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
