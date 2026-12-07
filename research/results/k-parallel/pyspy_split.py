#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""k-parallel (research/k-parallel.md): split py-spy's raw stacks of a
calibrate stage (profile.sh with SPY=1) by chain step and by what the main
thread was in (profile.sh records only the stage's own process). The step is
the first frame below `cal_chain.run` (`_solve_fields`: the K/G/B/pol solve
of the term, `bootstrap`: F, `applycal` and `flag_corrected`: A); the term
type comes from the stack where it can (`cal_delay`, `cal_gain`,
`cal_bandpass`, `cal_pol`). The leaf is `kernel` when its source line calls
the extension (`ext.` or `_core.`), `casacore` or `numpy` by file, else
`python`. Samples at RATE Hz (profile.sh: 10) with idle frames, so counts / RATE are
seconds of the main thread.

py-spy writes the paths relative to site-packages; SITE is that directory
(the venv's), to read the leaf's source line.

Usage: pyspy_split.py RATE SITE RAW [RAW...]
"""

import collections
import linecache
import re
import sys

FRAME = re.compile(r"^(.*) \((.*):(\d+)\)$")
TERMS = (
    ("cal_delay.py", "K"),
    ("cal_bandpass.py", "B"),
    ("cal_pol.py", "pol"),
    ("cal_fluxscale.py", "F"),
    ("flag_extend.py", "extend"),
    ("cal_gain.py", "G"),
)


SITE = ""


def leaf_kind(func, path, line):
    if not path.startswith("/"):
        path = f"{SITE}/{path}"
    src = linecache.getline(path, int(line))
    if "ext." in src or "_core." in src or "extension()" in src:
        return "kernel"
    if "casacore" in path:
        return "casacore"
    if "numpy" in path or "scipy" in path:
        return "numpy"
    return "python"


def split(raw):
    out = collections.Counter()
    with open(raw, errors="replace") as f:
        lines = f.readlines()
    for ln in lines:
        stack, _, n = ln.rstrip("\n").rpartition(" ")
        if not stack or ";" not in stack:
            continue
        frames = [FRAME.match(f) for f in stack.split(";")[1:]]
        frames = [f.groups() for f in frames if f]
        if not frames:
            continue
        names = [f"{fn} ({p.rsplit('/', 1)[-1]})" for fn, p, _ in frames]
        step = "outside chain"
        for i, nm in enumerate(names):
            if nm.startswith("run (cal_chain.py)") and i + 1 < len(names):
                step = names[i + 1].split(" ")[0]
                for fn, p, _ in frames[i + 1 :]:
                    hit = [t for f, t in TERMS if p.endswith(f)]
                    if hit:
                        step = f"{step}:{hit[0]}"
                        break
                break
        out[(step, leaf_kind(*frames[-1]))] += int(n)
    return out


def main():
    global SITE
    rate, SITE = float(sys.argv[1]), sys.argv[2]
    for raw in sys.argv[3:]:
        c = split(raw)
        total = sum(c.values())
        print(f"# {raw}: {total / rate:.0f} s of main-thread samples")
        steps = collections.defaultdict(dict)
        for (s, k), n in c.items():
            steps[s][k] = n
        for s, ks in sorted(steps.items(), key=lambda x: -sum(x[1].values())):
            tot = sum(ks.values())
            parts = ", ".join(
                f"{k} {v / rate:.0f}"
                for k, v in sorted(ks.items(), key=lambda x: -x[1])
            )
            print(f"{s:40s} {tot / rate:7.0f} s  ({parts})")


if __name__ == "__main__":
    main()
