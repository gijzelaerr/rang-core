# SPDX-License-Identifier: MIT
"""malloc-523: run a command and record the peak resident size of its whole
process tree (the stage's process and its spawned children summed), sampled
every 0.25 s from /proc, into `$TREERSS_DIR/<first argument>.json`.

    python treerss.py REAL-COMMAND ARGS...

Used as `rang-core` by tools/dev_bench.py (`nash.sh bins`), whose own
`max_rss_gb` (GNU time) is the largest single process only.
"""

import json
import os
import subprocess
import sys
import time

PAGE = os.sysconf("SC_PAGE_SIZE")


def tree(pid):
    pids, todo = [], [pid]
    while todo:
        p = todo.pop()
        pids.append(p)
        try:
            for tid in os.listdir(f"/proc/{p}/task"):
                with open(f"/proc/{p}/task/{tid}/children") as f:
                    todo.extend(int(k) for k in f.read().split())
        except OSError:
            pass
    return pids


def rss(pid):
    try:
        with open(f"/proc/{pid}/statm") as f:
            return int(f.read().split()[1]) * PAGE
    except (OSError, IndexError, ValueError):
        return 0


def main():
    cmd = sys.argv[1:]
    proc = subprocess.Popen(cmd)
    peak = peak_n = samples = 0
    t0 = time.time()
    while proc.poll() is None:
        pids = tree(proc.pid)
        total = sum(rss(p) for p in pids)
        if total > peak:
            peak, peak_n = total, len(pids)
        samples += 1
        time.sleep(0.25)
    out = os.environ.get("TREERSS_DIR")
    if out and len(cmd) > 1:
        rec = {
            "stage": cmd[1],
            "rc": proc.returncode,
            "seconds": round(time.time() - t0, 1),
            "tree_peak_rss_gb": round(peak / 2**30, 3),
            "processes_at_peak": peak_n,
            "samples": samples,
        }
        with open(os.path.join(out, f"{cmd[1]}.json"), "w") as f:
            json.dump(rec, f, indent=1)
    sys.exit(proc.returncode)


if __name__ == "__main__":
    main()
