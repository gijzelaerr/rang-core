# SPDX-License-Identifier: MIT
"""fieldcache-ws-477: one line per timing run from its `time.txt` and
`run/calibrate/summary.json` (run in the run root on nash)."""

import hashlib
import json
import re
from pathlib import Path


def wall(text):
    m = re.search(r"Elapsed \(wall clock\).*: (?:(\d+):)?(\d+):([\d.]+)", text)
    return int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def total(steps, kind, key):
    return sum(s[kind].get(key, 0) for s in steps)


def num(text, key):
    return float(re.search(rf"{key}.*: ([\d.]+)", text).group(1))


print(
    "cfg\trun\twall_s\tuser_s\tsys_s\trss_gb\tms_read_gb\tcache_read_gb\tfills"
    "\tread_s\tprepare_s\ttables_sha\tflag_sha"
)
for d in sorted(Path("time").glob("*/*")):
    t = (d / "time.txt").read_text()
    steps = json.loads((d / "run/calibrate/summary.json").read_text())["steps"]
    print(
        d.parent.name,
        d.name,
        f"{wall(t):.1f}",
        f"{num(t, 'User time'):.1f}",
        f"{num(t, 'System time'):.1f}",
        f"{num(t, 'Maximum resident set size') / 1e6:.3f}",
        f"{total(steps, 'io', 'read_bytes') / 1e9:.2f}",
        f"{total(steps, 'io', 'cache_read_bytes') / 1e9:.2f}",
        total(steps, "io", "cache_fills"),
        f"{total(steps, 'seconds', 'read'):.1f}",
        f"{total(steps, 'seconds', 'prepare'):.1f}",
        hashlib.sha256((d / "tables.sha").read_bytes()).hexdigest()[:12],
        (d / "flag.sha").read_text().strip()[:12],
        sep="\t",
    )
