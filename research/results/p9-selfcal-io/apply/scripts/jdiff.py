# SPDX-License-Identifier: MIT
"""Differences between two JSON summaries, timings and arm names left out."""
import json, sys, re
def flat(d, p=""):
    o = {}
    if isinstance(d, dict):
        for k, v in d.items(): o.update(flat(v, f"{p}.{k}"))
    elif isinstance(d, list):
        for i, v in enumerate(d): o.update(flat(v, f"{p}[{i}]"))
    else: o[p] = d
    return o
a, b = (flat(json.load(open(x))) for x in sys.argv[1:3])
skip = re.compile(r"seconds|finished|started|time|path|/|\\\\")
for k in sorted(set(a) | set(b)):
    if re.search(r"seconds|_time$|started|finished", k): continue
    va, vb = a.get(k, "<absent>"), b.get(k, "<absent>")
    if va != vb:
        sa, sb = str(va), str(vb)
        if sa.replace("M-", "X-").replace("O-", "X-").replace("A-", "X-") == sb.replace("M-", "X-").replace("O-", "X-").replace("A-", "X-"): continue
        print(k, "|", sa[:100], "|", sb[:100])
