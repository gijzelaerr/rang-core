#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""k-parallel (research/k-parallel.md): per-term wall and CPU use of a
calibrate stage. Runs COMMAND, samples every 0.5 s the CPU seconds (utime +
stime from /proc) of COMMAND's whole process tree, and time-stamps every new
line of LOG (the stage log dev_bench.py writes, `<out>/calibrate.log`). The
calibrate chain prints one line per term (`K K0 on fields [0]`), so a term's
segment runs from its line to the next. Writes OUT (JSON: samples, lines,
segments with wall seconds and mean cores). Linux only.

Usage: profile_terms.py LOG OUT -- COMMAND...
"""

import json
import os
import re
import subprocess
import sys
import time

TICK = os.sysconf("SC_CLK_TCK")
TERM = re.compile(r"^(\w+) (\S+) on fields")


def tree_cpu(root):
    """CPU seconds of `root` and its live descendants, plus the seconds of
    children they reaped (cutime, cstime)."""
    kids, stat = {}, {}
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            with open(f"/proc/{d}/stat") as f:
                s = f.read()
        except OSError:
            continue
        rest = s[s.rfind(")") + 2 :].split()
        ppid = int(rest[1])
        kids.setdefault(ppid, []).append(int(d))
        stat[int(d)] = sum(int(x) for x in rest[11:15])
    total, todo = 0, [root]
    while todo:
        p = todo.pop()
        total += stat.get(p, 0)
        todo.extend(kids.get(p, []))
    return total / TICK


def main():
    log, out = sys.argv[1], sys.argv[2]
    cmd = sys.argv[sys.argv.index("--") + 1 :]
    t0 = time.time()
    proc = subprocess.Popen(cmd)
    samples, lines, pos, peak = [], [], 0, 0.0
    # dev_bench.py runs the stage under /usr/bin/time -o; the file marks its exit
    tfile = os.path.splitext(log)[0] + ".time"
    born = done = None
    while True:
        rc = proc.poll()
        now = time.time() - t0
        cpu = tree_cpu(proc.pid) if rc is None else None
        if cpu is not None:
            peak = max(peak, cpu)
            samples.append((round(now, 2), round(cpu, 2)))
        if done is None and os.path.exists(tfile):
            done = now
        if os.path.exists(log):
            if born is None:
                born = now
            with open(log, errors="replace") as f:
                f.seek(pos)
                for line in f:
                    lines.append((round(now, 2), line.rstrip("\n")))
                pos = f.tell()
        if rc is not None:
            break
        time.sleep(0.5)
    end = time.time() - t0

    def cpu_at(t):
        best = (0.0, 0.0)
        for s in samples:
            if s[0] <= t:
                best = s
        return best[1]

    marks = [(t, m.group(1), m.group(2)) for t, ln in lines if (m := TERM.match(ln))]
    segs = []
    for i, (t, kind, name) in enumerate(marks):
        t1 = marks[i + 1][0] if i + 1 < len(marks) else (done or samples[-1][0])
        c0, c1 = cpu_at(t), cpu_at(t1)
        wall = t1 - t
        segs.append(
            {
                "type": kind,
                "name": name,
                "start": t,
                "wall_seconds": round(wall, 1),
                "cpu_seconds": round(c1 - c0, 1),
                "mean_cores": round((c1 - c0) / wall, 2) if wall > 0 else None,
            }
        )
    first = marks[0][0] if marks else end
    born = born or 0.0
    head = {
        "wall_seconds": round(first - born, 1),
        "cpu_seconds": round(cpu_at(first) - cpu_at(born), 1),
    }
    report = {
        "command": cmd,
        "rc": rc,
        "wall_seconds": round(end, 1),
        "stage_seconds": round((done or end) - born, 1),
        "cpu_seconds_last_sample": peak,
        "before_first_term": head,
        "segments": segs,
        "lines": lines,
        "samples": samples,
    }
    with open(out, "w") as f:
        json.dump(report, f, indent=1)
    for s in segs:
        print(
            f"{s['type']:7s} {s['name']:10s} {s['wall_seconds']:8.1f} s "
            f"{s['cpu_seconds']:9.1f} cpu-s {s['mean_cores']} cores"
        )
    sys.exit(rc)


if __name__ == "__main__":
    main()
