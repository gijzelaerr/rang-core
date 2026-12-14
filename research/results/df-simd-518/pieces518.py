"""The note's rule between two named arms of a run509.sh log (sum509.py
judges every arm against the first one only).

    python pieces518.py LOG BASE:ARM [BASE:ARM ...]
"""

import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path

runs = defaultdict(lambda: defaultdict(list))
arm = None
for line in (
    Path(sys.argv[1]).read_text(encoding="utf-8", errors="replace").splitlines()
):
    m = re.match(r"(\w+)\s+ext=", line)
    if m:
        arm = m.group(1)
        continue
    m = re.match(r"NT=(\d+) NCH=(\d+) .*median=([\d.]+) hash=", line)
    if m and arm:
        runs[(int(m.group(1)), int(m.group(2)))][arm].append(float(m.group(3)))
for pair in sys.argv[2:]:
    base, name = pair.split(":")
    for case, arms in runs.items():
        b, t = arms[base], arms[name]
        mb, mt = statistics.median(b), statistics.median(t)
        if max(t) < min(b) and mt <= 0.95 * mb:
            verdict = "faster"
        elif min(t) > max(b) and mt >= 1.05 * mb:
            verdict = "slower"
        else:
            verdict = "neither"
        print(
            f"{name} against {base}, {case[0]} x {case[1]}: {mb:.3f} -> {mt:.3f} s"
            f"  {100 * (mt / mb - 1):+.1f} %  {verdict}"
        )
