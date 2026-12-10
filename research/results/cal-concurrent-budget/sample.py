# SPDX-License-Identifier: MIT
"""Issue #456: sample a calibrate run's process tree each second, the parent
(`rang-core`) and the spawned child (Gsec, Asec, F) apart, until ROOT ends.

python3 sample.py ROOT_PID OUT.tsv

Columns: seconds since start, then CPU seconds (user + sys, cumulative) and
resident GB of the parent, of the child and of the whole tree."""

import os
import sys
import time
from pathlib import Path

root, out = int(sys.argv[1]), sys.argv[2]
tick = os.sysconf("SC_CLK_TCK")
page = os.sysconf("SC_PAGE_SIZE")


def tree(root):
    kids = {}
    for p in os.listdir("/proc"):
        if not p.isdigit():
            continue
        try:
            st = Path(f"/proc/{p}/stat").read_text()
        except OSError:
            continue
        kids.setdefault(int(st.rsplit(")", 1)[1].split()[1]), []).append(int(p))
    todo, seen = [root], []
    while todo:
        p = todo.pop()
        seen.append(p)
        todo += kids.get(p, [])
    return seen


def stat(p):
    try:
        f = Path(f"/proc/{p}/stat").read_text().rsplit(")", 1)[1].split()
        cmd = Path(f"/proc/{p}/cmdline").read_bytes().replace(b"\0", b" ")
    except OSError:
        return None
    return (int(f[11]) + int(f[12])) / tick, int(f[21]) * page / 2**30, cmd


def side(cmd):
    if (
        b"resource_tracker" in cmd
        or b"dev_bench.py" in cmd
        or cmd.startswith(b"/usr/bin/time")
    ):
        return "other"
    if b"multiprocessing.spawn" in cmd:
        return "child"
    if b"rang-core" in cmd or b"rang.core_cli" in cmd:
        return "parent"
    return "other"


t0 = time.time()
cpu_done = {"parent": 0.0, "child": 0.0, "other": 0.0}  # of ended processes
last = {}
with open(out, "w") as f:
    f.write(
        "t_s\tparent_cpu_s\tparent_rss_gb\tchild_cpu_s\tchild_rss_gb\ttree_rss_gb\n"
    )
    while os.path.exists(f"/proc/{root}"):
        now = {}
        cpu = dict(cpu_done)
        rss = {"parent": 0.0, "child": 0.0, "other": 0.0}
        for p in tree(root):
            s = stat(p)
            if s is None:
                continue
            k = side(s[2])
            now[p] = (k, s[0])
            cpu[k] += s[0]
            rss[k] += s[1]
        for p, (k, c) in last.items():  # ended since the last sample
            if p not in now:
                cpu_done[k] += c
                cpu[k] += c
        last = now
        f.write(
            f"{time.time() - t0:.1f}\t{cpu['parent']:.2f}\t{rss['parent']:.3f}\t"
            f"{cpu['child']:.2f}\t{rss['child']:.3f}\t{sum(rss.values()):.3f}\n"
        )
        f.flush()
        time.sleep(1.0)
