# SPDX-License-Identifier: MIT
"""Sample a process tree every N s from /proc: load, CPU (user/sys), RSS,
threads, read/write bytes, and CPU per thread.

usage: procmon.py <root-pid> <out.tsv> [interval]

<out.tsv>: one row per sample. main_cpu_s is the CPU of each process's main
thread (tid == pid), workers_cpu_s that of every other thread.
<out>.threads.tsv: cumulative CPU per thread name (comm) and process, the
last value seen for each thread (rewritten each sample), so exited rayon
workers still count."""

import os
import sys
import time

root, out = int(sys.argv[1]), sys.argv[2]
iv = float(sys.argv[3]) if len(sys.argv) > 3 else 10.0
tck = os.sysconf("SC_CLK_TCK")
page = os.sysconf("SC_PAGE_SIZE")
threads_out = out.rsplit(".", 1)[0] + ".threads.tsv"
seen = {}  # (pid, tid) -> (proc comm, thread comm, utime, stime)


def stat(path):
    with open(path) as f:
        s = f.read()
    comm = s[s.index("(") + 1 : s.rindex(")")]
    return comm, s[s.rindex(")") + 2 :].split()


def tree():
    kids = {}
    for p in os.listdir("/proc"):
        if p.isdigit():
            try:
                kids.setdefault(int(stat(f"/proc/{p}/stat")[1][1]), []).append(int(p))
            except Exception:  # noqa: BLE001, S110 (a process or thread exited)
                pass
    out, todo = [], [root]
    while todo:
        x = todo.pop()
        out.append(x)
        todo += kids.get(x, [])
    return out


with open(out, "w") as fh:
    fh.write(
        "t\tload1\tuser_s\tsys_s\tmain_cpu_s\tworkers_cpu_s\trss_gb\tthreads"
        "\tread_gb\twrite_gb\tnprocs\n"
    )
    t0 = time.time()
    while os.path.exists(f"/proc/{root}"):
        ut = st = main = work = rss = thr = rb = wb = 0
        procs = tree()
        for p in procs:
            try:
                pcomm, fl = stat(f"/proc/{p}/stat")
                ut += int(fl[11]) / tck
                st += int(fl[12]) / tck
                thr += int(fl[17])
                rss += int(fl[21]) * page
                with open(f"/proc/{p}/io") as f:
                    io = dict(x.split(": ") for x in f.read().splitlines())
                rb += int(io["read_bytes"])
                wb += int(io["write_bytes"])
                for t in os.listdir(f"/proc/{p}/task"):
                    try:
                        tcomm, tf = stat(f"/proc/{p}/task/{t}/stat")
                    except Exception:  # noqa: BLE001, S112 (the thread exited)
                        continue
                    u, s = int(tf[11]) / tck, int(tf[12]) / tck
                    seen[(p, int(t))] = (pcomm, tcomm, u, s)
                    if int(t) == p:
                        main += u + s
                    else:
                        work += u + s
            except Exception:  # noqa: BLE001, S110 (a process or thread exited)
                pass
        with open("/proc/loadavg") as f:
            load1 = f.read().split()[0]
        fh.write(
            f"{time.time() - t0:.1f}\t{load1}\t{ut:.1f}\t{st:.1f}\t{main:.1f}"
            f"\t{work:.1f}\t{rss / 1e9:.2f}\t{thr}\t{rb / 1e9:.2f}\t{wb / 1e9:.2f}"
            f"\t{len(procs)}\n"
        )
        fh.flush()
        groups = {}
        for (p, t), (pc, tc, u, s) in seen.items():
            key = (p, pc, "main" if t == p else tc)
            g = groups.setdefault(key, [0, 0.0, 0.0])
            g[0] += 1
            g[1] += u
            g[2] += s
        with open(threads_out + ".tmp", "w") as tf:
            tf.write("pid\tprocess\tthread\tn\tuser_s\tsys_s\n")
            for (p, pc, tc), (n, u, s) in sorted(
                groups.items(), key=lambda kv: -(kv[1][1] + kv[1][2])
            ):
                tf.write(f"{p}\t{pc}\t{tc}\t{n}\t{u:.1f}\t{s:.1f}\n")
        os.replace(threads_out + ".tmp", threads_out)
        time.sleep(iv)
