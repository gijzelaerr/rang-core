# SPDX-License-Identifier: MIT
"""Summarise py-spy raw (folded) profiles of `probe.sh`.

python spy.py gil <gil.txt> <rate>   # --gil: GIL-held seconds per thread
python spy.py tree <all.txt> <rate>  # --idle --native: seconds per thread,
                                     # inclusive per function, and the main
                                     # thread's children of the apply stage
"""

import re
import sys
from collections import Counter


def rows(path):
    with open(path) as f:
        lines = f.readlines()
    for line in lines:
        stack, _, n = line.rstrip().rpartition(" ")
        fr = stack.split(";")
        yield re.sub(r"\(\d+\)", "", fr[0]).strip(), fr[1:], int(n)


def name(frame):
    return re.sub(r" \(.*?:\d+\)$", "", frame)


def where(frame):
    return re.sub(r"\s*\((?:[^()]*/)?([^()/]*:\d+)\)$", r" [\1]", frame)


def gil(path, rate):
    th = Counter()
    for t, _, n in rows(path):
        th[t] += n
    print(
        "GIL-held seconds per thread:", {k: round(v / rate, 2) for k, v in th.items()}
    )


TREE = (
    "stage_apply",
    "applycal_groups",
    "writeback_session",
    "stage_version",
    "save",
    "_GeneratorContextManager.__enter__",
)


def tree(path, rate):
    th, inc, kids = Counter(), {}, {}
    for t, fr, n in rows(path):
        th[t] += n
        c = inc.setdefault(t, Counter())
        for f in {name(x) for x in fr}:
            c[f] += n
        if "MainThread" in t:
            fw = [where(x) for x in fr]
            for i, f in enumerate(fw):
                if f.split(" [")[0] in TREE:
                    nxt = fw[i + 1] if i + 1 < len(fw) else "(self)"
                    kids.setdefault(f, Counter())[nxt] += n
    print("seconds per thread:", {k: round(v / rate, 1) for k, v in th.items()})
    for t, c in inc.items():
        if th[t] < 3 * rate:
            continue
        print("== inclusive,", t)
        for f, v in c.most_common(40):
            print(f"  {v / rate:6.1f} {f[:110]}")
    for f, c in kids.items():
        tot = sum(c.values())
        if tot < rate / 2:
            continue
        print(f"== {f}  {tot / rate:.1f} s")
        for k, v in c.most_common(8):
            print(f"   {v / rate:6.1f} {k[:120]}")


{"gil": gil, "tree": tree}[sys.argv[1]](sys.argv[2], float(sys.argv[3]))
