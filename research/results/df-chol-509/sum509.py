"""Summarise a run509.sh log: per case and arm the three invocation
medians, their median, and the note's rule against the first arm (faster:
every invocation median below every one of the first arm's and the median
of medians at least 5 % lower; slower: the mirror).

    python sum509.py LOG
"""

import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path

runs = defaultdict(lambda: defaultdict(list))
hashes = defaultdict(set)
arm = None
for line in (
    Path(sys.argv[1]).read_text(encoding="utf-8", errors="replace").splitlines()
):
    m = re.match(r"(\w+)\s+ext=", line)
    if m:
        arm = m.group(1)
        continue
    m = re.match(r"NT=(\d+) NCH=(\d+) .*median=([\d.]+) hash=(\w+) var=(\w+)", line)
    if m and arm:
        case = (int(m.group(1)), int(m.group(2)))
        runs[case][arm].append(float(m.group(3)))
        hashes[case].add((m.group(4), m.group(5)))
for case, arms in runs.items():
    names = list(arms)
    base = arms[names[0]]
    b = statistics.median(base)
    print(f"{case[0]} x {case[1]}: output hashes {sorted(hashes[case])}")
    for name in names:
        t = arms[name]
        mm = statistics.median(t)
        verdict = ""
        if name != names[0]:
            if max(t) < min(base) and mm <= 0.95 * b:
                verdict = "faster"
            elif min(t) > max(base) and mm >= 1.05 * b:
                verdict = "slower"
            else:
                verdict = "neither"
            verdict = f"  {100 * (mm / b - 1):+.1f} % ({b / mm:.2f}x)  {verdict}"
        print(
            f"  {name:8s} {' '.join(f'{x:.3f}' for x in t)}  median {mm:.3f} s{verdict}"
        )
