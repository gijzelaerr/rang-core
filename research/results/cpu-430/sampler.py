# SPDX-License-Identifier: MIT
"""cpu-430 sampler (research/cpu-attribution-430.md section 5): measure.py plus threads and logs.

    python3 sampler.py OUTDIR [--follow GLOB]... [--period S] [--pin CPU] -- COMMAND ARGS...

Starts COMMAND in its own process group. Every PERIOD seconds (default 0.5) it records,
for every process of the group, utime and stime of the process and of each of its
threads, the threads' voluntary and involuntary context switches, and the VmRSS; and
the host's busy time. Lines that appear in files matching a --follow glob (re-globbed
every sample) are stamped with the time they were first seen. Writes

- OUTDIR/measure.json: measure.py's fields (wall_s, cpu_s, peak_rss_gb,
  neighbour_cores_mean/p95, exit_code, started, affinity) plus cpu_user_s, cpu_sys_s,
  the children's rusage after the wait, and every process's command line and start;
- OUTDIR/samples.jsonl.gz: one record per sample {t, host, p: {pid: [ut, st, rss]},
  th: {tid: [pid, ut, st, vcs, nvcs]}} in clock ticks and bytes, t from the start;
- OUTDIR/lines.jsonl.gz: {t, file, line} for every followed line.

Standard library only; Linux only. --pin moves the sampler, after COMMAND has started,
onto a core the command does not use; COMMAND carries its own numactl.
"""

import glob
import gzip
import json
import os
import resource
import signal
import subprocess
import sys
import time

TICK = os.sysconf("SC_CLK_TCK")
BOOT = None


def boot_time():
    with open("/proc/stat") as f:
        for line in f:
            if line.startswith("btime"):
                return int(line.split()[1])
    return 0


def host_busy():
    with open("/proc/stat") as f:
        v = [int(x) for x in f.readline().split()[1:]]
    idle = v[3] + v[4]
    return sum(v) - idle, sum(v)


def stat_fields(path):
    with open(path) as f:
        s = f.read()
    return s[s.rfind(")") + 2 :].split()


def group(pgid):
    out = {}
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            fields = stat_fields(f"/proc/{d}/stat")
        except OSError:
            continue
        if int(fields[2]) == pgid:
            out[int(d)] = fields
    return out


def rss(pid):
    try:
        with open(f"/proc/{pid}/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) * 1024
    except OSError:
        pass
    return 0


def threads(pid):
    out = {}
    try:
        tids = os.listdir(f"/proc/{pid}/task")
    except OSError:
        return out
    for t in tids:
        try:
            fields = stat_fields(f"/proc/{pid}/task/{t}/stat")
            vcs = nvcs = 0
            with open(f"/proc/{pid}/task/{t}/status") as f:
                for line in f:
                    if line.startswith("voluntary_ctxt_switches"):
                        vcs = int(line.split()[1])
                    elif line.startswith("nonvoluntary_ctxt_switches"):
                        nvcs = int(line.split()[1])
        except OSError:
            continue
        out[int(t)] = [pid, int(fields[11]), int(fields[12]), vcs, nvcs]
    return out


def cmdline(pid):
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return [a.decode(errors="replace") for a in f.read().split(b"\0") if a]
    except OSError:
        return []


class Follower:
    def __init__(self, patterns, sink, t0):
        self.patterns, self.sink, self.t0 = patterns, sink, t0
        self.pos, self.part = {}, {}

    def poll(self, now):
        for pat in self.patterns:
            for p in glob.glob(pat):
                try:
                    with open(p, "rb") as f:
                        f.seek(self.pos.get(p, 0))
                        data = f.read()
                        self.pos[p] = f.tell()
                except OSError:
                    continue
                if not data:
                    continue
                buf = self.part.get(p, b"") + data
                *lines, rest = buf.split(b"\n")
                self.part[p] = rest
                for line in lines:
                    rec = {"t": round(now - self.t0, 2), "file": p,
                           "line": line.decode(errors="replace")[:400]}  # fmt: skip
                    self.sink.write(json.dumps(rec) + "\n")


def main(argv):
    outdir, follow, period, pin = argv[0], [], 0.5, None
    i = 1
    while argv[i] != "--":
        if argv[i] == "--follow":
            follow.append(argv[i + 1])
            i += 2
        elif argv[i] == "--pin":
            pin = int(argv[i + 1])
            i += 2
        elif argv[i] == "--period":
            period = float(argv[i + 1])
            i += 2
        else:
            sys.exit(f"unknown option {argv[i]}")
    cmd = argv[i + 1 :]
    os.makedirs(outdir, exist_ok=True)
    boot = boot_time()
    t0 = time.monotonic()
    wall0 = time.time()
    started = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    proc = subprocess.Popen(cmd, start_new_session=True)
    pgid = proc.pid
    if pin is not None:  # after the start: COMMAND keeps this process's own affinity
        os.sched_setaffinity(0, {pin})
    seen, seen_u, seen_s, procs = {}, {}, {}, {}
    peak, others = 0, []
    sfile = gzip.open(os.path.join(outdir, "samples.jsonl.gz"), "wt")  # noqa: SIM115
    lfile = gzip.open(os.path.join(outdir, "lines.jsonl.gz"), "wt")  # noqa: SIM115
    fol = Follower(follow, lfile, t0)
    last_busy, last_total = host_busy()
    last_cpu, last_t = 0, t0
    ncpu = os.cpu_count()
    rc = None
    try:
        while rc is None:
            time.sleep(period)
            rc = proc.poll()
            now = time.monotonic()
            g = group(pgid)
            p, th, total_rss = {}, {}, 0
            for pid, f in g.items():
                ut, st = int(f[11]), int(f[12])
                r = rss(pid)
                total_rss += r
                p[pid] = [ut, st, r]
                seen[pid], seen_u[pid], seen_s[pid] = ut + st, ut, st
                if pid not in procs:
                    procs[pid] = {"cmd": cmdline(pid), "ppid": int(f[1]),
                                  "start_s": round(boot + int(f[19]) / TICK - wall0, 2)}  # fmt: skip
                elif procs[pid]["cmd"] != (c := cmdline(pid)) and c:  # after an exec
                    procs[pid]["cmd"] = c
                th.update(threads(pid))
            busy, total = host_busy()
            cpu = sum(seen.values())
            host_cores = (busy - last_busy) / max(total - last_total, 1) * ncpu
            own = (cpu - last_cpu) / TICK / max(now - last_t, 1e-9)
            others.append(max(host_cores - own, 0.0))
            peak = max(peak, total_rss)
            sfile.write(json.dumps({"t": round(now - t0, 2), "host": round(host_cores, 2),
                                    "p": p, "th": th}) + "\n")  # fmt: skip
            fol.poll(now)
            last_busy, last_total, last_cpu, last_t = busy, total, cpu, now
    except KeyboardInterrupt:
        os.killpg(pgid, signal.SIGTERM)
        rc = proc.wait()
    wall = time.monotonic() - t0
    fol.poll(time.monotonic())
    sfile.close()
    lfile.close()
    ru = resource.getrusage(resource.RUSAGE_CHILDREN)
    o = sorted(others)
    res = {
        "command": cmd, "started": started, "host": os.uname().nodename,
        "wall_s": round(wall, 2), "peak_rss_bytes": peak, "peak_rss_gb": round(peak / 1e9, 3),
        "exit_code": rc, "cpu_s": round(sum(seen.values()) / TICK, 1),
        "cpu_user_s": round(sum(seen_u.values()) / TICK, 1),
        "cpu_sys_s": round(sum(seen_s.values()) / TICK, 1),
        "rusage_children": {"user_s": round(ru.ru_utime, 1), "sys_s": round(ru.ru_stime, 1),
                            "maxrss_kb": ru.ru_maxrss, "nvcsw": ru.ru_nvcsw,
                            "nivcsw": ru.ru_nivcsw, "majflt": ru.ru_majflt,
                            "minflt": ru.ru_minflt},
        "neighbour_cores_mean": round(sum(o) / len(o), 2) if o else None,
        "neighbour_cores_p95": round(o[int(0.95 * (len(o) - 1))], 2) if o else None,
        "period_s": period, "affinity": sorted(os.sched_getaffinity(0)),
        "processes": {str(k): v for k, v in procs.items()},
    }  # fmt: skip
    with open(os.path.join(outdir, "measure.json"), "w") as f:
        json.dump(res, f, indent=1)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
