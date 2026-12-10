# SPDX-License-Identifier: MIT
"""Issue #82: each calibrate term's wall, CPU and cores from `sample.py`'s
stamped.log (term start "<type> <name> on fields", end "<type> <name>: N s")
and the stage summary's per-term seconds. python3 sections.py OUT..."""

import re
import sys
from pathlib import Path

for out in map(Path, sys.argv[1:]):
    start, rows = {}, []
    for line in (out / "stamped.log").read_text().splitlines():
        t, cpu, text = line.split("\t", 2)
        m = re.search(r"calibrate: (\S+) (\S+) on fields (.*)$", text)
        if m:
            start[m[2]] = (float(t), float(cpu), m[1], m[3])
            continue
        m = re.search(r"calibrate: (\S+) (\S+): ([0-9.]+) s \(read ([0-9.]+)", text)
        if m and m[2] in start:
            t0, c0, kind, fields = start.pop(m[2])
            w, c = float(t) - t0, float(cpu) - c0
            rows.append((kind, m[2], fields, float(m[3]), float(m[4]), w, c))
    print(f"# {out}")
    print("type\tname\tfields\tsummary_s\tread_s\tsampled_wall_s\tcpu_s\tcores")
    for kind, name, fields, s, r, w, c in rows:
        print(f"{kind}\t{name}\t{fields}\t{s:.1f}\t{r:.1f}\t{w:.1f}\t{c:.1f}\t{c / max(w, 1e-9):.2f}")
