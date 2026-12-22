# SPDX-License-Identifier: MIT
"""g7-nash amendment 1 (research/g7-nash.md section 9): WSClean threading and I/O search.

    python3 tune.py run LABEL ARM REP [FLAG ...]   # one timed run; inside an exclusive hold

g7_nash.py's `run` unchanged (copy, sync, pre-read, measure.py, numactl node 1, validity), with
the run root moved to this amendment's and WSClean's command line given extra FLAGs, inserted
before `-name`. The FLAG `@shm` puts WSClean's `-temp-dir` on /dev/shm (tmpfs) instead of the run
directory; its peak use is sampled every 2 s and written as tmpfs.json, since tmpfs pages are not
in the process's RSS. Runs land in R/<LABEL>/runs/<ARM>-j<J>-r<REP>/. GeMClean arms take no FLAGs.
"""

import json
import shutil
import subprocess
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import g7_nash as g

R = Path("/home/gijs/rang-data/outputs/20261222-g7-wsc-tune")
g.MS = R / "inputs/cal.ms"
g.V = R / "venv-070"
_command = g.command


def du(p):
    r = subprocess.run(
        ["du", "-sb", str(p)], capture_output=True, text=True, check=False
    )
    return int(r.stdout.split()[0]) if r.returncode == 0 and r.stdout else 0


def main(label, arm, rep, flags):
    shm = None
    extra = []
    for f in flags:
        if f == "@shm":
            shm = Path(f"/dev/shm/g7tune-{label}-{arm}-r{rep}")
        else:
            extra.append(f)
    if arm in g.GEM and flags:
        sys.exit("GeMClean arms take no flags")

    def command(a, j, d, ms, size=None):
        cmd, e = _command(a, j, d, ms, size)
        if a in g.GEM:
            return cmd, e
        cmd = [str(c) for c in cmd]
        i = len(cmd) - 1 - cmd[::-1].index("-name")
        cmd[i:i] = extra
        if shm:
            cmd[cmd.index("-temp-dir") + 1] = str(shm)
            b = cmd.index("--bind")
            cmd[b:b] = ["--bind", f"{shm}:{shm}"]
        return cmd, e

    g.command = command
    g.R = R / label
    peak = [0]
    stop = threading.Event()
    if shm:
        shutil.rmtree(shm, ignore_errors=True)
        shm.mkdir(parents=True)

        def poll():
            while not stop.wait(2.0):
                peak[0] = max(peak[0], du(shm))

        threading.Thread(target=poll, daemon=True).start()
    try:
        return g.run(arm, 16, rep)
    finally:
        stop.set()
        if shm:
            d = g.R / "runs" / f"{arm}-j16-r{rep}"
            if d.exists():
                (d / "tmpfs.json").write_text(
                    json.dumps({"dir": str(shm), "peak_bytes": peak[0],
                                "sampled": "du -sb every 2 s"}) + "\n"
                )  # fmt: skip
            shutil.rmtree(shm, ignore_errors=True)


if __name__ == "__main__":
    if len(sys.argv) < 5 or sys.argv[1] != "run":
        sys.exit(__doc__)
    sys.exit(main(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5:]))
