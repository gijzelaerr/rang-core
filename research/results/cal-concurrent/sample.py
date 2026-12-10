# SPDX-License-Identifier: MIT
"""Issue #82: sample a dev_bench run's CPU and RSS every second and stamp
each new line of its stage log, so that each calibrate term's wall and
cores (CPU s / wall s) can be read off (`sections.py`).

python3 sample.py OUT  (OUT: dev_bench's --out; ends when bench.json has a
calibrate record or after 3 h)."""

import os
import sys
import time
from pathlib import Path

out = Path(sys.argv[1])
log = out / "calibrate.log"
tick = os.sysconf("SC_CLK_TCK")
page = os.sysconf("SC_PAGE_SIZE")


def tree(root):
    kids = {}
    for p in os.listdir("/proc"):
        if not p.isdigit():
            continue
        try:
            st = open(f"/proc/{p}/stat").read()
        except OSError:
            continue
        ppid = int(st.rsplit(")", 1)[1].split()[1])
        kids.setdefault(ppid, []).append(int(p))
    todo, seen = [root], []
    while todo:
        p = todo.pop()
        seen.append(p)
        todo += kids.get(p, [])
    return seen


def cpu_rss(pids):
    cpu = rss = 0
    for p in pids:
        try:
            f = open(f"/proc/{p}/stat").read().rsplit(")", 1)[1].split()
        except OSError:
            continue
        # fields after ')': state=0 ... utime=11 stime=12 cutime=13 cstime=14 rss=21
        cpu += int(f[11]) + int(f[12]) + int(f[13]) + int(f[14])
        rss += int(f[21]) * page
    return cpu / tick, rss / 2**30


def find_root():
    me = os.getpid()
    for p in os.listdir("/proc"):
        if not p.isdigit() or int(p) == me:
            continue
        try:
            cmd = open(f"/proc/{p}/cmdline").read().split("\0")
        except OSError:
            continue
        if any(c.endswith("rang-core") for c in cmd[:3]) and "calibrate" in cmd and str(out) in " ".join(cmd):
            if not cmd[0].endswith("time"):
                return int(p)
    return None


t_end = time.time() + 3 * 3600
root = None
while root is None and time.time() < t_end:
    root = find_root()
    time.sleep(0.5)
t0 = time.time()
pos = 0
with open(out / "samples.tsv", "w") as s, open(out / "stamped.log", "w") as g:
    s.write("t\tcpu_s\trss_gb\tnproc\n")
    while time.time() < t_end and os.path.exists(f"/proc/{root}"):
        pids = tree(root)
        cpu, rss = cpu_rss(pids)
        t = time.time() - t0
        s.write(f"{t:.2f}\t{cpu:.2f}\t{rss:.3f}\t{len(pids)}\n")
        s.flush()
        if log.exists():
            with open(log) as f:
                f.seek(pos)
                for line in f.readlines():
                    if line.endswith("\n"):
                        g.write(f"{t:.2f}\t{cpu:.2f}\t{line}")
                pos = f.tell()
            g.flush()
        time.sleep(1.0)
