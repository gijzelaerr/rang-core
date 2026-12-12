"""weights-split-496: per run, GeMClean's weights phase, wall, peak RSS and the
weights phase's RSS peak from image-report.json; image stage from the bench log.
Usage: python table.py <bench/dev-img-3k dir>"""

import json
import re
import sys
from pathlib import Path

d = Path(sys.argv[1])
for run in ["main-1", "branch-1", "branch-2", "main-2", "main-3", "branch-3"]:
    rep = d / run / "image-report.json"
    if not rep.exists():
        continue
    r = json.loads(rep.read_text())
    s = r["seconds"]
    wph = next(p for p in r["memory"]["phases"] if p["label"] == "weights")
    out = (d / f"{run}.out").read_text()
    m = re.search(r"image: rc (\d+), ([\d.]+) s", out)
    print(
        f"| {run} | {s['weights']:.2f} | {s['wall']:.1f} | {m.group(2) if m else '-'} "
        f"| {r['peak_memory_bytes'] / 1e9:.2f} | {wph['rss_peak_bytes'] / 1e9:.2f} |"
    )
