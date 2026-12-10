"""summary.py <logs dir>: per arm (log tag), runs, passes, runs whose estimate a modelled phase set, headroom and peak ranges (MB).
Reads the REPORT line where the test printed one, else the test's own 'estimate E bytes, peak resident P bytes' line."""

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

arms = defaultdict(list)
for f in sorted(Path(sys.argv[1]).glob("*-*.log")):
    tag = f.stem.rsplit("-", 1)[0]
    t = f.read_text(encoding="utf-8", errors="replace")
    ok = "test result: ok" in t
    m = re.search(r"^REPORT (.*)$", t, re.MULTILINE)
    if m:
        r = json.loads(m.group(1))
        e = r["memory_estimate"]
        est, peak, read = (
            e["bytes"],
            r["peak_memory_bytes"],
            e["inputs"]["resident_peak"],
        )
        model = est > 1.03 * read + 1
        setter = next(
            (p["label"] for p in r["memory"]["phases"] if p["rss_peak_bytes"] == peak),
            "?",
        )
    else:
        m = re.search(
            r"^estimate (\d+) bytes, peak resident (\d+) bytes", t, re.MULTILINE
        )
        if not m:
            arms[tag].append((ok, None, None, None, None))
            continue
        est, peak = map(int, m.groups())
        model, setter = None, "?"
    arms[tag].append((ok, est - peak, peak, model, setter))
for tag, rows in arms.items():
    v = [r for r in rows if r[1] is not None]
    setters = defaultdict(int)
    for r in v:
        setters[r[4]] += 1
    models = [r[3] for r in v if r[3] is not None]
    print(
        f"{tag:10s} runs {len(rows):3d} passed {sum(r[0] for r in rows):3d} "
        f"model-set {sum(models) if models else '-'} "
        f"headroom MB {min(r[1] for r in v) / 1e6:7.2f} to {max(r[1] for r in v) / 1e6:7.2f} "
        f"peak MB {min(r[2] for r in v) / 1e6:7.2f} to {max(r[2] for r in v) / 1e6:7.2f} "
        f"peak set by {dict(setters)}"
    )
