#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""k-parallel (research/k-parallel.md): per-term wall and CPU use of a
calibrate stage. Runs COMMAND, samples every 0.5 s the CPU seconds (utime +
stime from /proc) of COMMAND's whole process tree, and time-stamps every new
entry (depth 1 and 2) under WATCH (`<out>/run/calibrate`, where the chain
writes each term's table as soon as it is solved). A term's segment runs from
the previous new entry (or the stage's start) to its table. The stage runs
from the appearance of LOG (`<out>/calibrate.log`) to that of `LOG` with
`.time` being written (dev_bench.py runs the stage under /usr/bin/time -o,
which writes it at the exit). Writes OUT
(JSON: samples, events, segments with wall seconds and mean cores). Linux
only.

Usage: profile_terms.py LOG WATCH OUT -- COMMAND...
"""

import json
import os
import subprocess
import sys
import time

TICK = os.sysconf("SC_CLK_TCK")


def tree_cpu(root):
    """CPU seconds of `root` and its live descendants (reaped children
    included through cutime and cstime)."""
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
        kids.setdefault(int(rest[1]), []).append(int(d))
        stat[int(d)] = sum(int(x) for x in rest[11:15])
    total, todo = 0, [root]
    while todo:
        p = todo.pop()
        total += stat.get(p, 0)
        todo.extend(kids.get(p, []))
    return total / TICK


def entries(watch):
    out = set()
    try:
        for a in os.listdir(watch):
            out.add(a)
            pa = os.path.join(watch, a)
            if os.path.isdir(pa) and not a.endswith((".tab", ".ms")):
                for b in os.listdir(pa):
                    out.add(f"{a}/{b}")
    except OSError:
        pass
    return out


def main():
    log, watch, out = sys.argv[1:4]
    cmd = sys.argv[sys.argv.index("--") + 1 :]
    t0 = time.time()
    proc = subprocess.Popen(cmd)
    samples, events, seen = [], [], set()
    tfile = os.path.splitext(log)[0] + ".time"
    born = done = None
    while True:
        rc = proc.poll()
        now = round(time.time() - t0, 2)
        if rc is None:
            samples.append((now, round(tree_cpu(proc.pid), 2)))
        if born is None and os.path.exists(log):
            born = now
        # time -o opens the file at the start and writes it at the exit
        if done is None and os.path.exists(tfile) and os.path.getsize(tfile) > 0:
            done = now
        if born is not None and done is None:
            new = entries(watch) - seen
            for e in sorted(new):
                events.append((now, e))
            seen |= new
        if rc is not None:
            break
        time.sleep(0.5)
    end = round(time.time() - t0, 2)

    def cpu_at(t):
        best = 0.0
        for s in samples:
            if s[0] <= t:
                best = s[1]
        return best

    born = born or 0.0
    done = done or end
    segs, prev = [], born
    for t, e in events + [(done, "<stage exit>")]:
        if t <= prev and segs:
            segs[-1]["entries"].append(e)
            continue
        wall = t - prev
        cpu = cpu_at(t) - cpu_at(prev)
        segs.append(
            {
                "entries": [e],
                "start": round(prev - born, 1),
                "wall_seconds": round(wall, 1),
                "cpu_seconds": round(cpu, 1),
                "mean_cores": round(cpu / wall, 2) if wall > 0 else None,
            }
        )
        prev = t
    report = {
        "command": cmd,
        "rc": rc,
        "wall_seconds": end,
        "stage_seconds": round(done - born, 1),
        "stage_cpu_seconds": round(cpu_at(done) - cpu_at(born), 1),
        "segments": segs,
        "events": events,
        "samples": samples,
    }
    with open(out, "w") as f:
        json.dump(report, f, indent=1)
    for s in segs:
        print(
            f"{s['start']:8.1f} {s['wall_seconds']:8.1f} s {s['cpu_seconds']:9.1f} "
            f"cpu-s {s['mean_cores']} cores  {' '.join(s['entries'])[:100]}"
        )
    sys.exit(rc)


if __name__ == "__main__":
    main()
