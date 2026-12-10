# SPDX-License-Identifier: MIT
"""Summarise `probe.py`'s phases.json files: per phase the summed wall and
thread CPU, the loop's wall, and on the worker thread the compute time
outside the kernel against its CPU (a gap is time the thread waited:
for the GIL, since `_compute_chunk` reads no MS).

    python phases.py probe/<name>/phases.json ...
"""

import json
import sys
from collections import defaultdict


def summary(path):
    with open(path) as f:
        d = json.load(f)
    rec = d["records"]
    start = [r for r in rec if r[0] == "loop_start"]
    end = [r for r in rec if r[0] == "loop_end"]
    loop = sum(e[2] - s[2] for s, e in zip(start, end))
    lo = min(s[2] for s in start)
    hi = max(e[2] for e in end)
    tot = defaultdict(lambda: [0, 0.0, 0.0])
    for tag, thread, t0, t1, cpu in rec:
        if tag in ("loop_start", "loop_end") or t0 < lo or t1 > hi:
            continue
        side = "ms" if thread == "MainThread" else "worker"
        k = (tag, side)
        tot[k][0] += 1
        tot[k][1] += t1 - t0
        tot[k][2] += cpu
    print(
        f"{path}: serial={d['serial']} loop wall {loop:.1f} s, chunks {sum(s[4] for s in start)}"
    )
    for (tag, side), (n, wall, cpu) in sorted(tot.items()):
        print(
            f"  {tag:9s} {side:6s} n={n:4d} wall {wall:7.2f} s  thread cpu {cpu:7.2f} s"
        )
    side = "worker" if not d["serial"] else "ms"
    comp, kern = tot[("compute", side)], tot[("kernel", side)]
    py_wall = comp[1] - kern[1]
    py_cpu = comp[2] - kern[2]
    print(
        f"  compute outside the kernel: wall {py_wall:.2f} s, cpu {py_cpu:.2f} s, "
        f"waiting {py_wall - py_cpu:.2f} s"
    )
    io = tot[("read", "ms")][1] + tot[("write", "ms")][1] + tot[("keep_old", "ms")][1]
    print(f"  MS thread read+keep_old+write {io:.2f} s; compute {comp[1]:.2f} s")
    out = defaultdict(float)
    for tag, _thread, t0, t1, _cpu in rec:
        if tag not in ("loop_start", "loop_end") and (t1 <= lo or t0 >= hi):
            out[tag] += t1 - t0
    last = max(r[3] for r in rec if r[0] not in ("loop_start", "loop_end"))
    print(
        f"  outside the loop: { {k: round(v, 2) for k, v in out.items()} }; "
        f"loop starts at {lo:.1f} s, ends at {hi:.1f} s, last record {last:.1f} s "
        "(from the probe's import)"
    )


for p in sys.argv[1:]:
    summary(p)
