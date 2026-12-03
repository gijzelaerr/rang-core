# SPDX-License-Identifier: MIT
"""Compare the FITS hashes of runs of run.py: compare.py RECORD.json RECORD.json ...
(the first is the reference; an arm of dsize-limit8-arms.json as FILE:ARM)."""

import json
import sys
from pathlib import Path


def load(name):
    file, _, arm = name.partition(".json:")
    if arm:
        return json.loads(Path(file + ".json").read_text())[arm]
    return json.loads(Path(name).read_text())


ref = load(sys.argv[1])
bad = 0
for name in sys.argv[1:]:
    r = load(name)
    files = r["fits_sha256"]
    differ = [
        f
        for f in sorted(set(files) | set(ref["fits_sha256"]))
        if files.get(f) != ref["fits_sha256"].get(f)
    ]
    bad += len(differ) + (not files)
    peak = (r["peak_memory_bytes"] or 0) / 2**30
    e = (r.get("memory_estimate") or {}).get("bytes", 0) / 2**30
    wall = r.get("wall_seconds", r.get("wall_s"))
    print(f"{name}: {len(files)} FITS, {len(differ)} differ; peak {peak:.2f} GiB, "
          f"estimate {e:.2f}, wall {wall:.0f} s {differ[:3]}")  # fmt: skip
sys.exit(bool(bad))
