# SPDX-License-Identifier: MIT
"""model-write-481 (#481): one line of JSON for a selfcal-alone run: wall
time and peak RSS from /usr/bin/time, the model step's seconds from the
selfcal reports, and one SHA-256 over the MS's files (table.lock left out,
as tools/dev_bench.py) and one over the stage's files that are not JSON
(the reports hold wall times)."""

import hashlib
import json
import re
import sys
from pathlib import Path

d, arm, commit = Path(sys.argv[1]), sys.argv[2], sys.argv[3]


def tree(root, keep):
    h = hashlib.sha256()
    n = 0
    for p in sorted(root.rglob("*")):
        if p.is_file() and keep(p):
            h.update(p.relative_to(root).as_posix().encode())
            with open(p, "rb") as f:
                for block in iter(lambda: f.read(1 << 22), b""):
                    h.update(block)
            n += 1
    return h.hexdigest(), n


def find(node, out):
    if isinstance(node, dict):
        if "rows_written" in node and "wall_seconds" in node:
            out.append(node)
        for v in node.values():
            find(v, out)
    elif isinstance(node, list):
        for v in node:
            find(v, out)
    return out


time_text = (d / "selfcal.time").read_text()
wall = re.search(r"Elapsed \(wall clock\) time.*: (\S+)", time_text).group(1)
seconds = sum(float(v) * 60**k for k, v in enumerate(reversed(wall.split(":"))))
rss = int(re.search(r"Maximum resident set size.*: (\d+)", time_text).group(1))
models = {}
for report in sorted((d / "run" / "selfcal").rglob("*.json")):
    try:
        for m in find(json.loads(report.read_text()), []):
            models[json.dumps(m, sort_keys=True)] = m
    except (ValueError, OSError):
        pass
ms_hash, ms_files = tree(d / "dev-smoke.ms", lambda p: p.name != "table.lock")
stage_hash, stage_files = tree(d / "run" / "selfcal", lambda p: p.suffix != ".json")
print(
    json.dumps(
        {
            "run": d.name,
            "arm": arm,
            "commit": commit,
            "selfcal_wall_seconds": round(seconds, 2),
            "max_rss_gb": round(rss / 1048576, 2),
            "model_wall_seconds": [
                round(m["wall_seconds"], 3) for m in models.values()
            ],
            "model_rows_written": [m["rows_written"] for m in models.values()],
            "ms_sha256": ms_hash,
            "ms_files": ms_files,
            "selfcal_files_sha256": stage_hash,
            "selfcal_files": stage_files,
        }
    )
)
