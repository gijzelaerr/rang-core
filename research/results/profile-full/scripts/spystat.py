# SPDX-License-Identifier: MIT
"""Summarise a py-spy raw (collapsed) profile.

usage: spystat.py <spy.txt> [top] [pattern]

Prints samples per process and thread, then for each thread with >= 2 % of
the samples: inclusive share per frame (each frame counted once per stack),
and self share (leaf frame). `pattern` (regex) keeps only matching frames in
the inclusive table (default: rang code, Python or Rust)."""

import re
import sys
from collections import Counter, defaultdict

path = sys.argv[1]
top = int(sys.argv[2]) if len(sys.argv) > 2 else 30
pat = re.compile(
    sys.argv[3] if len(sys.argv) > 3 else r"rang|gemclean|core/src|src/|\.rs"
)

per_thread = Counter()
incl = defaultdict(Counter)
leaf = defaultdict(Counter)
total = 0
STRIP = True
deep = defaultdict(Counter)


def short(f):
    f = re.sub(r"\s+\(/[^)]*/(site-packages|python/|core/src/|src/)", r" (\1", f)
    return f[:160]


for line in open(path, errors="replace"):  # noqa: SIM115
    line = line.rstrip("\n")
    if not line:
        continue
    stack, _, n = line.rpartition(" ")
    try:
        n = int(n)
    except ValueError:
        continue
    frames = stack.split(";")
    proc = thread = "?"
    rest = []
    for f in frames:
        if f.startswith("process "):
            proc = f[:60]
        elif f.startswith("thread "):
            thread = f[:40]
        else:
            rest.append(f)
    key = (proc, thread)
    per_thread[key] += n
    total += n
    for f in {short(x) for x in rest}:
        incl[key][f] += n
    if rest:
        leaf[key][short(rest[-1])] += n
        hits = [short(x) for x in rest if pat.search(x)]
        deep[key][" < ".join(hits[-2:][::-1]) if hits else "(none)"] += n

print(f"total samples {total}")
for (p, t), n in per_thread.most_common(40):
    print(f"{n:>9} {100 * n / total:6.2f} %  {p}  {t}")
for key, n in per_thread.most_common():
    if n < 0.02 * total:
        break
    print(f"\n=== {key[0]} {key[1]}: {n} samples ({100 * n / total:.1f} %)")
    print("-- inclusive (matching frames), share of this thread")
    shown = 0
    for f, c in incl[key].most_common():
        if pat.search(f):
            print(f"{100 * c / n:6.2f} %  {f}")
            shown += 1
            if shown >= top:
                break
    print("-- wall by deepest matching frame (< its matching caller)")
    for f, c in deep[key].most_common(top):
        print(f"{100 * c / n:6.2f} %  {f}")
    print("-- self (leaf)")
    for f, c in leaf[key].most_common(top // 2):
        print(f"{100 * c / n:6.2f} %  {f}")
