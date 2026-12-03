"""F8's GPU jobs on glacier start only when nothing waits in the host's heavy lock (the coordinator,
2026-12-03): B-target's trainer had backfilled past P10's exclusive ticket and held it up.

python gpu_gate.py check          exit 0: no ticket waits, no exclusive hold, the GPU is free and P10's
                                  timing_run.sh has ended; otherwise exit 1 and the reason
python gpu_gate.py exec -- CMD    inside the hold: the same look at the queue, exit 75 (the driver gives
                                  the lock back and tries again) if a ticket waits, else CMD's exit code
Anything unreadable counts as waiting.
"""

import re
import subprocess
import sys

LOCK = "C:/Users/gijsm/Github/rang/tools/heavy_lock.py"
GPU = "C:/Users/gijsm/.gpu/gpu_run.py"
# bash running the script itself, not a shell whose command text only mentions it
P10 = re.compile(r'^"?[^"]*bash(\.exe)?"? (\S*/)?timing_run\.sh( |$)')
# and its arms run by hand (the b-on3 repeat): python running timing_arm.py itself
P10_ARM = re.compile(r'^"?[^"]*python(\.exe)?"?\s+(\S*/)?timing_arm\.py( |$)')


def waiting(text):
    """Why F8 must not start, from `heavy_lock.py status` output, or None."""
    lines = [x.strip() for x in text.splitlines()]
    head = [x for x in lines if x.startswith("exclusive:")]
    if len(head) != 1 or not any(x.startswith("shared:") for x in lines):
        return "lock status unreadable"
    if head[0] != "exclusive: free":
        return "an exclusive hold"
    if any(x.startswith("queue ") for x in lines):
        return "a ticket waits"
    return None


def p10(processes):
    """Whether P10's driver is among the command lines (None: unreadable, so it counts)."""
    if processes is None:
        return "process list unreadable"
    hit = [c for c in processes if P10.match(c.strip()) or P10_ARM.match(c.strip())]
    return "P10's timing run is on" if hit else None


def status():
    try:
        return subprocess.run(
            [sys.executable, LOCK, "status", "--sample", "1"],
            capture_output=True, text=True, timeout=120, check=False,
        ).stdout  # fmt: skip
    except (OSError, subprocess.TimeoutExpired):
        return ""


def processes():
    cmd = "Get-CimInstance Win32_Process | ForEach-Object { $_.CommandLine }"
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command", cmd],
            capture_output=True, text=True, errors="replace", timeout=120, check=False,
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired):
        return None
    lines = [x for x in r.stdout.splitlines() if x.strip()]
    lines = [x for x in lines if "Get-CimInstance Win32_Process" not in x]
    return lines if r.returncode == 0 and len(lines) > 20 else None


def gpu_holder():
    try:
        r = subprocess.run(
            [sys.executable, GPU, "lock-holder"],
            capture_output=True, text=True, timeout=120, check=False,
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired):
        return "unreadable"
    return r.stdout.strip() if r.returncode == 0 else "unreadable"


def main():
    why = waiting(status()) or p10(processes())
    if sys.argv[1:] == ["check"]:
        holder = gpu_holder()
        why = why or (f"the GPU is held by {holder}" if holder else None)
        print(why or "clear")
        return 1 if why else 0
    if len(sys.argv) > 3 and sys.argv[1:3] == ["exec", "--"]:
        if why:
            print(f"gpu_gate: {why}: lock given back", flush=True)
            return 75
        return subprocess.call(sys.argv[3:])
    raise SystemExit(__doc__)


if __name__ == "__main__":
    sys.exit(main())
