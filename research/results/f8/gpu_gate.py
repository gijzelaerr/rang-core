"""F8's GPU jobs on glacier start only when nothing waits in the host's heavy lock (the coordinator,
2026-12-03): B-target's trainer had backfilled past P10's exclusive ticket and held it up.

python gpu_gate.py check          exit 0: no ticket waits, no exclusive hold, the GPU is free and P10's
                                  timing_run.sh has ended; otherwise exit 1 and the reason
python gpu_gate.py exec -- CMD    inside the hold: the same look at the queue, exit 75 (the driver gives
                                  the lock back and tries again) if a ticket waits, else CMD's exit code
P10's b-on3 repeat starts within 5 minutes after timing_run.sh ends, so its absence must have been seen
for QUIET_S without a gap of more than GAP_S between looks (STATE keeps since when).
Anything unreadable counts as waiting.
"""

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

LOCK = "C:/Users/gijsm/Github/rang/tools/heavy_lock.py"
GPU = "C:/Users/gijsm/.gpu/gpu_run.py"
# bash running the script itself, not a shell whose command text only mentions it
P10 = re.compile(r'^"?[^"]*bash(\.exe)?"? (\S*/)?timing_run\.sh( |$)')
# and its arms run by hand (the b-on3 repeat): python running timing_arm.py itself
P10_ARM = re.compile(r'^"?[^"]*python(\.exe)?"?\s+(\S*/)?timing_arm\.py( |$)')

STATE = Path("D:/rang/outputs/20261128-f8/p10-absent.json")
QUIET_S, GAP_S = 600, 300


def quiet(busy, state, now):
    """(why not yet, new state) from whether P10 is seen and since when it was not."""
    if busy:
        return busy, None
    if not state or not 0 <= now - state["seen"] <= GAP_S or now < state["since"]:
        state = {"since": now, "seen": now}  # first look, or the looks were interrupted
    state = {"since": state["since"], "seen": now}
    left = QUIET_S - (now - state["since"])
    return (f"P10 absent, {left:.0f} s of the wait left" if left > 0 else None), state


def p10_quiet():
    try:
        state = json.loads(STATE.read_text(encoding="utf-8"))
        state = {"since": float(state["since"]), "seen": float(state["seen"])}
    except (OSError, ValueError, KeyError, TypeError):
        state = None
    why, new = quiet(p10(processes()), state, time.time())
    if new is None:
        STATE.unlink(missing_ok=True)
    else:
        STATE.write_text(json.dumps(new), encoding="utf-8")
    return why


# Critical priority (the coordinator, 2026-12-06: F8 is on v0.6.0's critical path): F8's own ticket is
# served before every normal ticket, so a waiting normal shared ticket no longer holds the gate; an
# exclusive hold or a waiting exclusive ticket (timing runs) still does.
CRITICAL = os.environ.get("F8_GATE_CRITICAL") == "1"


def waiting(text, critical=None):
    """Why F8 must not start, from `heavy_lock.py status` output, or None."""
    critical = CRITICAL if critical is None else critical
    lines = [x.strip() for x in text.splitlines()]
    head = [x for x in lines if x.startswith("exclusive:")]
    if len(head) != 1 or not any(x.startswith("shared:") for x in lines):
        return "lock status unreadable"
    if head[0] != "exclusive: free":
        return "an exclusive hold"
    queue = [x for x in lines if x.startswith("queue ")]
    if critical:
        queue = [x for x in queue if "(exclusive" in x]
    if queue:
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
    away = p10_quiet()  # looked at every time, so a busy lock does not stop the count
    why = waiting(status()) or away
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
