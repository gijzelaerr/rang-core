# SPDX-License-Identifier: MIT
"""#65 cost instrument, the same for every arm (research/selfcal-caracal-65.md 4.1).

    python3 measure.py OUT.json -- COMMAND ARGS...

Starts COMMAND in its own process group and samples once a second: the summed
VmRSS of every process in the group, the group's CPU time and the host's busy
CPU time (/proc/stat). Writes OUT.json with the wall (monotonic, start to exit),
the peak summed RSS, the exit code and the neighbour load (host busy cores minus
the group's, mean and p95 over the samples). Exits with COMMAND's exit code.
Standard library only; Linux only.
"""

import json
import os
import signal
import subprocess
import sys
import time

TICK = os.sysconf("SC_CLK_TCK")


def host_busy():
    """(busy jiffies, total jiffies) of all CPUs from /proc/stat."""
    with open("/proc/stat") as f:
        v = [int(x) for x in f.readline().split()[1:]]
    idle = v[3] + v[4]
    return sum(v) - idle, sum(v)


def group_pids(pgid):
    out = []
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            with open(f"/proc/{d}/stat") as f:
                s = f.read()
        except OSError:
            continue
        fields = s[s.rfind(")") + 2 :].split()
        if int(fields[2]) == pgid:
            out.append((int(d), fields))
    return out


def sample(pgid):
    """(summed RSS bytes, summed CPU jiffies) of the process group."""
    rss = cpu = 0
    for pid, fields in group_pids(pgid):
        cpu += int(fields[11]) + int(fields[12])  # utime, stime
        try:
            with open(f"/proc/{pid}/status") as f:
                for line in f:
                    if line.startswith("VmRSS:"):
                        rss += int(line.split()[1]) * 1024
                        break
        except OSError:
            pass
    return rss, cpu


def main(argv):
    out, sep, cmd = argv[0], argv[1], argv[2:]
    if sep != "--" or not cmd:
        sys.exit("usage: measure.py OUT.json -- COMMAND ...")
    t0 = time.monotonic()
    started = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    proc = subprocess.Popen(cmd, start_new_session=True)
    pgid = proc.pid
    peak = 0
    samples = []
    # Dead children's CPU is not visible per process; track the group's CPU
    # as the running maximum of live CPU plus what exited processes had.
    seen = {}
    last_busy, last_total = host_busy()
    last_cpu_total = 0
    last_t = t0
    rc = None
    try:
        while rc is None:
            time.sleep(1.0)
            rc = proc.poll()
            rss, _ = sample(pgid)
            for pid, fields in group_pids(pgid):
                seen[pid] = int(fields[11]) + int(fields[12])
            cpu_total = sum(seen.values())
            busy, total = host_busy()
            now = time.monotonic()
            dt = now - last_t
            ncpu = os.cpu_count()
            host_cores = (busy - last_busy) / max(total - last_total, 1) * ncpu
            own_cores = (cpu_total - last_cpu_total) / TICK / max(dt, 1e-9)
            peak = max(peak, rss)
            samples.append((round(now - t0, 1), rss, round(host_cores, 2),
                            round(own_cores, 2)))  # fmt: skip
            last_busy, last_total, last_cpu_total, last_t = (
                busy, total, cpu_total, now)  # fmt: skip
    except KeyboardInterrupt:
        os.killpg(pgid, signal.SIGTERM)
        rc = proc.wait()
    wall = time.monotonic() - t0
    others = sorted(max(h - o, 0.0) for _, _, h, o in samples)
    res = {
        "command": cmd,
        "started": started,
        "host": os.uname().nodename,
        "wall_s": round(wall, 2),
        "peak_rss_bytes": peak,
        "peak_rss_gb": round(peak / 1e9, 3),
        "exit_code": rc,
        "cpu_s": round(sum(seen.values()) / TICK, 1),
        "neighbour_cores_mean": round(sum(others) / len(others), 2) if others else None,
        "neighbour_cores_p95": others[int(0.95 * (len(others) - 1))]
        if others
        else None,
        "affinity": sorted(os.sched_getaffinity(0)),
        "samples": samples,
    }
    with open(out, "w") as f:
        json.dump(res, f)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
