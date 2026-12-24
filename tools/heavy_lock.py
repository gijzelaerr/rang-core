# SPDX-License-Identifier: MIT
"""One CPU-heavy job at a time across native Windows and WSL on this host.

Usage (from Windows or WSL, any Python 3.10+):

    python tools/heavy_lock.py run -- <command> [args...]            # exclusive
    python tools/heavy_lock.py run --slots 4 --mem 8 -- <command>    # shared
    python tools/heavy_lock.py run --priority critical ... -- <command>  # jump the queue
    python tools/heavy_lock.py run --drain 0 ... -- <command>        # no backfill past me
    python tools/heavy_lock.py run --slots 8 --no-lend -- <command>  # timed: no lending
    python tools/heavy_lock.py lend <pid|slot file>  # a running hold lends from now
    python tools/heavy_lock.py lend --off <pid|slot file>
    python tools/heavy_lock.py status
    python tools/heavy_lock.py break     # only after checking the owner is gone

The lock is a directory on D: (``D:\\rang\\locks\\heavy``, ``/mnt/d/rang/locks/heavy``
from WSL; ``RANG_HEAVY_LOCK`` overrides). Creating a directory is atomic on NTFS
and through WSL's drive mount, whereas ``flock`` taken inside WSL is invisible to
Windows processes. The directory holds ``owner.json`` (system, host, pid,
command, start time). From WSL an exclusive run also takes
``flock ~/.rang-heavy.lock``, so older scripts that lock only that file still
wait for it.

A lock left by a dead process on the same system is removed automatically; one
left by the other system is reported and waited on, never broken silently.

Waiters queue first come, first served (added 2026-11-11, after a check-all
waited three hours while later jobs won the 10 s polling race). Each waiter
writes a ticket ``<time_ns>-<system>-<pid>.json`` in the sibling directory
``heavy-queue``; only the oldest live ticket may start. A waiter refreshes its
ticket's modification time at every poll; a ticket not refreshed for
``STALE_TICKET_S`` seconds (its waiter crashed or was killed) is removed.

Shared jobs (added 2026-11-11: one job at a time left 80-90 % of the 16
threads idle). ``run --slots N --mem G`` runs alongside other shared jobs while
the total stays within ``CAPACITY_SLOTS`` threads and ``CAPACITY_MEM_GB`` GB;
each shared job keeps a heartbeat file in ``heavy-slots``. A plain ``run`` (or
``--exclusive``) is exclusive as before: it waits until no shared job runs, then
holds the whole host. Use exclusive for timing and tuning runs, shared for
builds, tests, check-all and scoring. The head of the queue starts as soon as
it fits; later tickets may backfill past it for a limited time (below).
Older copies of this helper know nothing of shared jobs or tickets: call the
main checkout's copy.

A priority lane (added 2026-11-13, research/speedup-tools.md): ``run
--priority critical`` writes its ticket with ``CRITICAL_OFFSET_NS`` (10**18)
subtracted from the time in its name. The name keeps the shape
``<20 digits>-<system>-<pid>.json``, so every copy of this helper, including
the older ones already loaded in running waiters, sorts critical tickets
before every normal ticket and serves them first, in their own order. Nothing
is preempted: a critical ticket at the head of the queue waits for the
running jobs exactly like a normal one, so a critical exclusive ticket still
drains the shared jobs first, and every normal ticket waits behind it. Use it
only for the critical path of a release (the E2 and E3 acceptance runs);
builds, checks, timing runs and everything else queue normal.

Nested runs (added 2026-11-14): ``run`` sets ``RANG_HEAVY_LOCK_HELD`` to
``<slots>:<mem GB>`` (the host's capacity for an exclusive run) in its
child's environment. A ``run`` started with that variable set, such as
``tools/check_all.py`` wrapped in ``heavy_lock.py run`` (it takes the lock
itself), does not queue again: it runs its command inside the existing hold
and says so. Queueing again held the outer slots idle for five hours behind
the inner ticket, and deadlocks when the queue is full. A nested request for
more than the hold gets a warning and still runs.

Real use (added 2026-11-14): ``status`` samples, for ``SAMPLE_S`` seconds, the
CPU time of each hold's process tree on this system (psutil when the Python
running the helper has it; otherwise ``/proc`` on Linux and WSL, or the Win32
API through ctypes on Windows) and prints it next to the booked slots. A hold
whose tree uses under ``IDLE_PER_SLOT`` (5 %) of one core per booked slot is
marked IDLE; a hold of the other system (WSL from Windows and back) shows
``n/a``. The last line is ``booked N slots, using ~M cores``.

WSL from Windows (added 2026-11-21): a hold launched through ``wsl.exe`` is
one idle process on the Windows side. On Windows ``status`` therefore also
reads WSL's process table (one ``wsl.exe python3`` call before and one after
the sample) and adds, per hold, the CPU of the WSL processes carrying the
hold's ``RANG_HEAVY_LOCK_PID`` (``run`` sets it and passes it in ``WSLENV``),
and of the trees running its ``wsl ... --`` command (holds started before the
marker); holds registered from WSL are measured by their pid's tree. Such a
hold prints ``incl. WSL``. Not counted: Docker containers, whose processes
are children of containerd, not of the hold.

The figure is one ``SAMPLE_S`` snapshot of the whole tree (children and
grandchildren included). A job in I/O or swap wait reads low even when
``ps``'s ``%CPU``, an average over the process's life, reads high (F6 on
nash, 2026-11-21).

Memory (added 2026-11-21): each hold also shows its tree's resident set
(WSL side included) against its booked GB, ``OVER`` when above it, and the
last line the total and the number of holds over their booking. Resident
memory is an upper bound (pages shared between processes count once each);
swapped-out pages are not counted. It only reports:
nothing is ever stopped or released automatically.

Conservative backfill (added 2026-11-16, research/lock-backfill.md): strict
first come, first served kept a 4-slot 46 GB head waiting for about an hour
while one 6 GB hold left 42 of 48 GB, and every ticket behind it, 1-slot 2 GB
jobs included, waited with 14 of 16 slots free. Now a shared ticket further
back may start while the head does not fit, if it fits the slots and memory
free right now after reserving room, in queue order, for every earlier
backfill-aware shared ticket that fits too (``decide``). Backfill stops once
the head has waited its drain limit since its ticket was taken (the head's own
``run --drain MIN``, written into its ticket; default ``RANG_HEAVY_DRAIN_MIN``,
15 minutes; 0 means strict first come, first served), so the running jobs
drain and the head starts (since 2026-12-09 a fill may still start, below). An
exclusive head is backfilled past in the same
way until its limit. A critical head is never backfilled past, so critical
keeps its meaning (served first, never preempting). Exclusive tickets never
backfill themselves, and a backfill never uses the oversized-job-runs-alone
rule. Backfilled holds carry ``"backfill": true`` in their slot file; ``status``
marks them and prints how long each ticket has waited. Copies of this helper
from before this change start only at the head and never backfill; their
tickets (no ``drain_s`` key) get no reservation, since they would not start
into it.

Lending idle booked CPU (added 2026-11-29, research/lock-lend.md): a hold
books its slots for life, but on nash a 32-slot ``snel run`` used 6-17
cores in self-calibration while tickets queued. Every shared hold started by
this helper without ``run --no-lend`` measures itself at each heartbeat
(``METER_EVERY_S``): its tree's cumulative CPU, reaped children included
(``/proc`` cutime/cstime; a Job Object on Windows), and the host's busy CPU
(``/proc/stat``; ``GetSystemTimes``, which includes WSL's VM). It writes the
peak of 1-minute means over the last 10 minutes to ``heavy-cpu/<slot file>``,
a directory older copies never read. A tree that ever holds ``wsl.exe`` or a
container client is blind and never lends. A shared ticket whose booked slots
do not fit may start on lent CPU ("borrow") if memory fits at booked figures
(memory is never lent); the lenders' effective use (sustained peak plus
``lend_margin``, at most their booking; every other hold at its booking) plus
its slots fits ``CAPACITY_SLOTS``; every fresh host figure plus margin, plus
the bookings of holds younger than the window, plus its slots fits that
system's cores; and the overbooking stays within ``RANG_HEAVY_LEND_MAX``
(0.25; 0 turns lending off) of ``CAPACITY_SLOTS``. It passes the backfill
gates: a head that fits or could borrow goes first, never past a critical
head or a head past its drain limit. Exclusive tickets, ``--no-lend``
tickets and tickets of older copies never borrow; exclusive, ``--no-lend``,
borrowed (until 2026-12-09, below) and older holds never lend (until ``lend`` turns it on, below). A borrowed hold carries ``"borrow": N``
in its slot file; ``status`` marks it and each lender's sustained figure.
Without a fresh measurement nothing is lent, so holds and waiters of older
copies keep their behaviour.

Late lending (added 2026-11-30, research/lock-lend.md): ``lend <pid|slot
file>`` makes a running shared hold that does not lend (``run --no-lend``, or
a hold of an older copy) lend from now on; ``lend --off`` undoes it. It writes
a flag ``heavy-lend/<slot file>`` (``"lend": true, "since": <UTC>``), which the
new code reads in place of the slot file's ``"lend"``, so the flag survives a
holder that rewrites its slot file. On POSIX it also rewrites the slot file
atomically with ``"lend": true, "lend_late": <UTC>``, so that waiters of the
previous copy, which read only the slot file, lend too (every heartbeat only
touches the slot file's mtime). And it starts a detached meter (``_meter``,
under ``nice 19`` and ``ionice -c3``) on the hold's pid, which writes the same
``heavy-cpu`` sidecar as ``run``'s heartbeat and exits when the hold's process
does. It needs ``/proc`` (Linux, WSL): a Windows Job Object cannot adopt a
running tree. The usual rules hold: memory is never lent, nothing is lent
before the meter covers ``LEND_WINDOW_S``, and the cap is ``RANG_HEAVY_LEND_MAX``.
Borrowed holds and exclusive holds cannot lend late.

Thread caps (added 2026-11-30, issue #67, research/lock-threads.md): DD16's
snelkat solves used about 14 cores in a 6-slot hold, because rayon, OpenMP and
BLAS size their pools by the host's cores. ``run`` now exports
``RAYON_NUM_THREADS``, ``OMP_NUM_THREADS``, ``MKL_NUM_THREADS`` and
``OPENBLAS_NUM_THREADS`` to its command, each equal to ``--slots`` for a shared
hold and to ``min(RANG_HEAVY_SLOTS, CPU count)`` (the whole of what the lock
books: the host's 16 cores on glacier) for an exclusive one. A variable the
command's environment already sets, even to a higher value, is kept. The
names and values the lock set are listed in ``RANG_HEAVY_THREADS_SET``
(``NAME=VALUE,...``): snelkat's own BLAS caps (``snel``'s ``pin_threads``,
``tests/conftest.py``, both 1 thread) treat a listed value as a ceiling, not as
an explicit setting, and still apply, and a run below this one (a test that
clears ``RANG_HEAVY_LOCK_HELD``) replaces them with its own figure. From
Windows the lock-set names and the marker also go into ``WSLENV``, so a
``wsl.exe`` command is capped too. What then follows them by default: every
rayon pool the core builds without an explicit size (the solves, applies,
predicts, flaggers and gridders at ``threads`` 0), GeMClean without ``-j``,
``image.threads`` and ``data.threads`` left null, and pytest-xdist workers in
``snel.check`` (at most the hold's slots, with the rayon threads shared
between them). An explicit figure (``-j 16``, ``image.threads: 16``) still
wins. ``run`` prints a warning at start when an inherited thread variable,
``-j N`` or a ``threads=N`` override in the command exceeds the hold, and
``status`` marks a hold ``CPU OVER`` when its tree's snapshot, or the lend
meter's sustained figure, exceeds its slots by more than ``OVER_TOLERANCE``
(``slots`` x 1.1 + 0.5 cores); the last line counts such holds.

Jobs under Git Bash (added 2026-12-02, research/lock-msys.md): on Windows every
hold's ``run``, ``--no-lend`` and exclusive ones included, puts itself into a
pair of nested Job Objects before it starts its command. The outer one is
named after the pid and creation time of ``run``; the lend meter and ``status``
read CPU (exited processes included) and members from it. The single job used
before allowed breakaway, which msys then requests for each program it starts,
so a job under Git Bash measured ~0 cores and lent its slots; and the parent
walk of ``status`` ended at the first msys process that had exited. Windows
measurements of older copies no longer lend. If the job cannot be made, ``run``
says so, the hold lends nothing and ``status`` uses the parent walk and marks
it. A failed reading restarts the lending window. On Linux the tree now also
holds the orphans left in the job's process groups.

Other Linux hosts (added 2026-11-16, research/nash-host.md): off Windows and
WSL the lock directory defaults to ``~/rang-data/locks/heavy`` (the data area
that stands in for ``D:\\rang``), not ``/mnt/d``. ``RANG_HEAVY_NICE=N`` (POSIX
only, unset by default) runs every command ``run`` starts, nested ones
included, under ``nice -n N``; ``N = 19`` adds ``ionice -c3`` (idle I/O) when
``ionice`` is on PATH. It only covers commands started through ``run``: on a
host shared with other people, prefix everything else yourself. Set
``RANG_HEAVY_SLOTS`` and ``RANG_HEAVY_MEM_GB`` to the share of such a host the
project may use; the lock sees only this account's jobs, not other users'.

Liveness, a read-only status, fill and lending (added 2026-12-09):

- On Windows ``pid_alive`` reads ``ERROR_ACCESS_DENIED`` from ``OpenProcess``
  as alive (a process of another user, an elevated one, or a caller with a
  restricted token), as POSIX reads ``EPERM``; any other failure is dead.
  Before, such a waiter's ticket and hold were swept as dead. A dead
  exclusive owner whose pid is reused by a protected process is now waited
  on rather than removed; ``break`` covers that.
- ``status`` removes nothing: ``live_tickets`` and ``live_shared`` take
  ``sweep=False`` there, skip dead and stale files without unlinking them,
  and leave them (slot files, CPU sidecars, lend flags, tickets) to the next
  waiter's poll. ``status`` also prints, per waiting ticket, what ``decide``
  says now ("may start: ..." or "waits for ..."), and on the lending line the
  slots a borrower could take under each gate (cores, host, cap).
- Fill (research/lock-backfill.md): on nash a 260 GB head past its drain
  limit kept 20-28 of 44 slots idle for 40+ minutes. Now, past the drain
  limit, a shared ticket of this helper (``"fill": true`` in its ticket) may
  still start if it fits what is free now and, with every hold filled during
  any drain (``"fill": true`` in the slot file) and every earlier fill ticket
  that would start too, fits beside the head's whole booking in both slots
  and memory (``fill_room``). The head then starts at the latest when every
  hold that ran before its drain has ended, as without fill; a fill can
  delay it only within that bound. No fill past an exclusive, oversized or
  critical head, a ``--drain 0`` head, or a head that fits or could borrow;
  a fill never borrows. An exclusive head still drains everything.
- Lending (research/lock-lend.md): the meter also writes ``tree_lend``, the
  peak of 5-minute means (``LEND_TREE_SPAN_S``) over the window, and a hold
  lends against it when present (``tree_peak``, the 1-minute figure, for
  holds of older copies). Bursty holds averaging 1-7 of 8-16 booked cores
  lent 0 because a 1-minute burst reached the booking. A borrowed hold lends
  once measured, like any other (before, borrowed holds never lent, so under
  churn the lendable pool shrank). The host bound, the cap and the memory
  rule are unchanged: memory is never lent.

The command's program on Windows (added 2026-12-10, issue #373): ``run``
resolves the program before it queues (``resolve_child``). A bare name is
looked up on the caller's PATH, as the shell would; ``CreateProcess`` alone
searched the interpreter's directory and System32 first, so ``bash`` from Git
Bash started WSL. A relative program (``.venv/Scripts/python.exe``) is made
absolute against the current directory. A bare ``bash`` that still resolves
to WSL's launcher under Git Bash is refused with a hint. A program that is not
found ends ``run`` with 127 before it takes a ticket. POSIX is unchanged.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

STALE_TICKET_S = 120.0
# Subtracted from the time in a critical ticket's name, so that it sorts before
# every normal ticket while keeping the 20-digit shape (see the module notes).
CRITICAL_OFFSET_NS = 10**18
PRIORITIES = ("normal", "critical")
CAPACITY_SLOTS = int(os.environ.get("RANG_HEAVY_SLOTS", "16"))
CAPACITY_MEM_GB = float(os.environ.get("RANG_HEAVY_MEM_GB", "48"))
DRAIN_VAR = "RANG_HEAVY_DRAIN_MIN"
DRAIN_DEFAULT_MIN = 15.0
NICE_VAR = "RANG_HEAVY_NICE"
# Lending of idle booked CPU (research/lock-lend.md).
LEND_VAR = "RANG_HEAVY_LEND_MAX"
LEND_DEFAULT = 0.25  # overbooking cap, as a fraction of CAPACITY_SLOTS
LEND_WINDOW_S = 600.0  # the sustained figure: peak over the last 10 min ...
LEND_SPAN_S = 60.0  # ... of 1-minute means
# What a hold lends against (2026-12-09): the peak of 5-minute means over the
# same window, written as ``tree_lend``. Bursty holds (builds, benches) whose
# 1-minute peak touched their booking lent nothing while averaging 1-7 cores.
LEND_TREE_SPAN_S = 300.0
METER_EVERY_S = 20.0  # a hold's heartbeat and measurement interval
METER_STALE_S = 90.0  # a measurement older than this is ignored
# In a Windows sidecar ("job"): measured by the outer job (`_WinJob`). Older
# copies' Windows sidecars lack it and miss everything below Git Bash.
JOB_MARK = "outer"
# A process tree containing one of these runs work the tree cannot see.
BLIND_NAMES = frozenset(
    {"wsl.exe", "docker", "docker.exe", "podman", "podman.exe", "nerdctl"}
)


def lend_fraction(environ=None) -> float:
    """``RANG_HEAVY_LEND_MAX`` clipped to 0-1 (0: no lending), else the default."""
    value = (os.environ if environ is None else environ).get(LEND_VAR, "")
    try:
        return min(1.0, max(0.0, float(value)))
    except ValueError:
        return LEND_DEFAULT


def lend_margin(cores: float) -> float:
    """Cores added to a sustained figure before anything is lent against it."""
    return max(2.0, 0.25 * cores)


def nice_level(environ=None) -> int | None:
    """``RANG_HEAVY_NICE`` clipped to 1-19, or None (unset, 0, unreadable, Windows)."""
    if sys.platform == "win32":
        return None
    value = (os.environ if environ is None else environ).get(NICE_VAR, "")
    try:
        level = min(19, int(value))
    except ValueError:
        return None
    return level if level > 0 else None


def niced(command: list[str], environ=None) -> list[str]:
    """``command`` under ``nice -n N`` (and ``ionice -c3`` at 19) when asked."""
    level = nice_level(environ)
    if level is None:
        return list(command)
    prefix = ["nice", "-n", str(level)]
    if level == 19 and shutil.which("ionice"):
        prefix += ["ionice", "-c3"]
    return prefix + list(command)


class ChildNotFound(ValueError):
    """``run``'s command cannot be started; raised before any queueing."""


def _wsl_launcher(path: str, environ) -> bool:
    """Whether ``path`` is WSL's ``bash.exe`` (System32 or the WindowsApps alias)."""
    import ntpath

    if ntpath.splitext(ntpath.basename(path))[0].lower() != "bash":
        return False
    here = ntpath.normcase(ntpath.dirname(ntpath.abspath(path)))
    root = environ.get("SystemRoot") or environ.get("SYSTEMROOT") or r"C:\Windows"
    homes = [ntpath.join(root, "System32"), ntpath.join(root, "Sysnative")]
    local = environ.get("LOCALAPPDATA")
    if local:
        homes.append(ntpath.join(local, "Microsoft", "WindowsApps"))
    return here in {ntpath.normcase(h) for h in homes}


def resolve_child(
    command: list[str], cwd=None, environ=None, platform=None, which=None
) -> list[str]:
    """The command ``run`` starts, with its program resolved as the caller's
    shell would (issue #373). Windows only; elsewhere ``command`` as given.

    ``CreateProcess`` searches the interpreter's directory, the current one
    and System32 before PATH, so a bare ``bash`` from Git Bash started WSL's
    launcher, and it did not find a relative program such as
    ``.venv/Scripts/python.exe``; both failed only after the lock wait. Here a
    bare name is looked up on the caller's PATH (``shutil.which``), a path is
    made absolute against ``cwd``, and WSL's ``bash.exe`` reached by a bare
    ``bash`` from Git Bash (``MSYSTEM`` set) is refused with a hint. Raises
    ``ChildNotFound``; the arguments are passed unchanged."""
    import ntpath

    platform = sys.platform if platform is None else platform
    if platform != "win32" or not command:
        return list(command)
    environ = os.environ if environ is None else environ
    which = shutil.which if which is None else which
    cwd = os.getcwd() if cwd is None else str(cwd)
    exe = command[0]
    if ntpath.dirname(exe) or ntpath.splitdrive(exe)[0]:
        found = which(ntpath.join(cwd, exe))
        if not found:
            raise ChildNotFound(f"no program {exe!r} (relative to {cwd})")
        return [ntpath.abspath(found), *command[1:]]
    found = which(exe, path=environ.get("PATH"))
    if not found:
        raise ChildNotFound(f"{exe!r} is not on PATH")
    if environ.get("MSYSTEM") and _wsl_launcher(found, environ):
        raise ChildNotFound(
            f"{exe!r} resolves to WSL's launcher {found} from Git Bash; pass Git "
            "Bash by path (e.g. 'C:/Program Files/Git/bin/bash.exe') or run "
            "WSL explicitly ('wsl -- bash ...')"
        )
    return [ntpath.abspath(found), *command[1:]]


def default_drain_s(environ=None) -> float:
    """Seconds a head may be backfilled past (``RANG_HEAVY_DRAIN_MIN``, minutes)."""
    value = (os.environ if environ is None else environ).get(DRAIN_VAR, "")
    try:
        return max(0.0, float(value)) * 60.0
    except ValueError:
        return DRAIN_DEFAULT_MIN * 60.0


def system() -> str:
    if sys.platform == "win32":
        return "windows"
    if "microsoft" in platform.release().lower():
        return "wsl"
    return sys.platform


def lock_dir() -> Path:
    env = os.environ.get("RANG_HEAVY_LOCK")
    if env:
        return Path(env)
    if sys.platform == "win32":
        return Path(r"D:\rang\locks\heavy")
    if system() == "wsl":
        return Path("/mnt/d/rang/locks/heavy")
    return Path.home() / "rang-data" / "locks" / "heavy"


def queue_dir(d: Path) -> Path:
    return d.parent / (d.name + "-queue")


def slots_dir(d: Path) -> Path:
    return d.parent / (d.name + "-slots")


def mutex_dir(d: Path) -> Path:
    return d.parent / (d.name + "-mutex")


def cpu_dir(d: Path) -> Path:
    """Holds' own CPU measurements, one sidecar per slot file (same name)."""
    return d.parent / (d.name + "-cpu")


def lend_dir(d: Path) -> Path:
    """Late lending flags (``lend``), one per slot file (same name); a sibling
    directory no older copy reads or sweeps (research/lock-lend.md)."""
    return d.parent / (d.name + "-lend")


ERROR_ACCESS_DENIED = 5


def _last_error() -> int:
    """The calling thread's last Win32 error, as saved by a ``use_last_error``
    library (``_k32``); a function so tests can stand in for it."""
    import ctypes

    return ctypes.get_last_error()


def pid_alive(pid: int) -> bool:
    if sys.platform == "win32":
        import ctypes

        kernel32 = _k32()
        # PROCESS_QUERY_LIMITED_INFORMATION
        handle = kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            # Access denied: the process exists but belongs to another user,
            # runs elevated, or this token is restricted. Alive, as POSIX
            # treats EPERM. Anything else (87: no such pid) is gone.
            return _last_error() == ERROR_ACCESS_DENIED
        code = ctypes.c_ulong()
        ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        kernel32.CloseHandle(handle)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def read_owner(d: Path) -> dict | None:
    try:
        return json.loads((d / "owner.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def describe(owner: dict | None) -> str:
    if owner is None:
        return "owner unknown (owner.json missing or being written)"
    return f"{owner['system']} pid {owner['pid']} since {owner['start']}: {owner['command']}"


def try_acquire(d: Path, command: list[str]) -> bool:
    d.parent.mkdir(parents=True, exist_ok=True)
    try:
        d.mkdir()
    except FileExistsError:
        return False
    owner = {
        "system": system(),
        "host": socket.gethostname(),
        "pid": os.getpid(),
        "command": " ".join(command),
        "start": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    (d / "owner.json").write_text(json.dumps(owner), encoding="utf-8")
    return True


def _unlink(path: Path, tries: int = 200) -> bool:
    """Remove a ticket or slot file. On Windows another waiter reading it (any
    poll reads every ticket and slot file) makes unlink fail with WinError 32;
    retry for up to 10 s like ``release``, then leave it for the stale-ticket
    sweep. Raising here instead killed a waiter that had just taken the lock,
    so the lock was never released (issue 31). Sweeps pass ``tries=1``: the
    next poll tries again."""
    for attempt in range(tries):
        if attempt:
            time.sleep(0.05)
        try:
            path.unlink(missing_ok=True)
            return True
        except PermissionError:
            pass
    return False


def release(d: Path) -> None:
    # On Windows a waiter reading owner.json holds it open for a moment, and
    # unlink or rmdir then fails with WinError 32 (found by check-speed under
    # load): retry for up to 10 s rather than leave the lock behind.
    for attempt in range(200):
        try:
            (d / "owner.json").unlink(missing_ok=True)
            d.rmdir()
            return
        except FileNotFoundError:
            return
        except PermissionError:
            if attempt == 199:
                raise
            time.sleep(0.05)


def stale(d: Path) -> bool:
    if not d.exists():
        return False
    owner = read_owner(d)
    if owner is None:
        # A just-created lock has no owner.json yet; treat as stale only if old.
        try:
            return time.time() - d.stat().st_mtime > 60
        except OSError:
            return False
    return owner["system"] == system() and not pid_alive(int(owner["pid"]))


def _fresh(path: Path, stale_s: float) -> bool:
    try:
        return time.time() - path.stat().st_mtime <= stale_s
    except OSError:
        return False


def ticket_name(priority: str = "normal", now_ns: int | None = None) -> str:
    """``<20 digits>-<system>-<pid>.json``; critical tickets sort first."""
    if priority not in PRIORITIES:
        raise ValueError(f"priority {priority!r} not in {PRIORITIES}")
    t = time.time_ns() if now_ns is None else now_ns
    if priority == "critical":
        t -= CRITICAL_OFFSET_NS
    return f"{t:020d}-{system()}-{os.getpid()}.json"


def take_ticket(
    d: Path,
    slots: int | None = None,
    mem: float = 0.0,
    priority: str = "normal",
    drain_s: float | None = None,
    lend: bool = True,
) -> Path:
    q = queue_dir(d)
    q.mkdir(parents=True, exist_ok=True)
    t = q / ticket_name(priority)
    info = {
        "pid": os.getpid(),
        "system": system(),
        "slots": slots,
        "mem": mem,
        # Also marks a backfill-aware waiter (research/lock-backfill.md).
        "drain_s": default_drain_s() if drain_s is None else max(0.0, drain_s),
        # May borrow lent CPU (research/lock-lend.md); absent in older tickets.
        "lend": bool(lend) and slots is not None,
        # May fill past a draining head (research/lock-backfill.md, 2026-12-09);
        # only such tickets get room reserved during a drain.
        "fill": slots is not None,
    }
    if priority != "normal":
        info["priority"] = priority  # read by status only; the name decides
    t.write_text(json.dumps(info), encoding="utf-8")
    return t


def live_tickets(
    d: Path,
    stale_s: float = STALE_TICKET_S,
    first_only: bool = False,
    sweep: bool = True,
) -> list[tuple[Path, dict]]:
    """The live tickets in queue order with their contents; dead and stale
    tickets are skipped, and removed on the way when ``sweep`` (waiters do;
    ``status`` never removes anything)."""
    q = queue_dir(d)
    if not q.exists():
        return []
    out: list[tuple[Path, dict]] = []
    for t in sorted(q.glob("*.json")):
        try:
            info = json.loads(t.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            info = {}
        dead = info.get("system") == system() and not pid_alive(
            int(info.get("pid", 0) or 0)
        )
        if dead or not _fresh(t, stale_s):
            if sweep:
                _unlink(t, tries=1)
            continue
        out.append((t, info))
        if first_only:
            break
    return out


def first_live_ticket(d: Path, stale_s: float = STALE_TICKET_S) -> Path | None:
    live = live_tickets(d, stale_s, first_only=True)
    return live[0][0] if live else None


def ticket_time_ns(t: Path) -> int | None:
    """When the ticket was taken (the critical offset added back), or None."""
    try:
        ns = int(t.name[:20])
    except ValueError:
        return None
    return ns + CRITICAL_OFFSET_NS if ns < CRITICAL_OFFSET_NS else ns


def is_critical(t: Path) -> bool:
    try:
        return int(t.name[:20]) < CRITICAL_OFFSET_NS
    except ValueError:
        return False


def waited_s(t: Path, now_ns: int | None = None) -> float:
    """Seconds since the ticket was taken (its mtime is refreshed every poll)."""
    taken = ticket_time_ns(t)
    if taken is None:
        return 0.0
    now = time.time_ns() if now_ns is None else now_ns
    return max(0.0, (now - taken) / 1e9)


def drain_limit_s(info: dict) -> float:
    """The head's own drain limit, or this helper's default for an older ticket."""
    limit = info.get("drain_s")
    try:
        return max(0.0, float(limit))
    except (TypeError, ValueError):
        return default_drain_s()


def hold_age_s(hold: dict, now_s: float) -> float | None:
    """Seconds since the hold started (its slot file's ``start``), or None."""
    try:
        start = datetime.fromisoformat(str(hold.get("start")))
    except ValueError:
        return None
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    return now_s - start.timestamp()


def lends(hold: dict) -> bool:
    """Whether the hold may lend: its late flag (``lend``, attached by
    ``live_shared`` as ``_late``) when it has one, else its slot file's
    ``"lend"``. The flag outlives a slot file rewritten without the mark."""
    late = hold.get("_late")
    if isinstance(late, dict):
        return late.get("lend") is True
    return hold.get("lend") is True


def borrowed(hold: dict) -> bool:
    """A hold that started on lent CPU. Only a lending ticket borrows, so it
    lends in its turn once measured (2026-12-09; before, borrowed holds never
    lent, and under churn the lendable pool shrank to nothing). A late flag
    turned off (``lend --off``) still stops it."""
    late = hold.get("_late")
    if isinstance(late, dict) and late.get("lend") is not True:
        return False
    try:
        return int(hold.get("borrow") or 0) > 0
    except (TypeError, ValueError):
        return False


def msys_blind(cpu: dict) -> bool:
    """A Windows sidecar of an older copy: it may have missed the whole job."""
    return cpu.get("system") == "windows" and cpu.get("job") != JOB_MARK


def lender_use(hold: dict) -> int | None:
    """A lending hold's effective use (its sustained figure plus the margin,
    at most its booking), or None when the hold does not lend.

    It lends only if the new code started it without ``--no-lend``
    (``"lend": true``), or it borrowed (``"borrow"``: only lending tickets
    borrow, 2026-12-09), and its own fresh measurement (``_cpu``, attached by
    ``live_shared``) is not blind and covers the whole window. The figure is
    the peak of 5-minute means (``tree_lend``) when the hold's meter writes
    it, else the peak of 1-minute means (``tree_peak``, older meters).
    """
    booked = int(hold.get("slots") or 0)
    cpu = hold.get("_cpu")
    if not (lends(hold) or borrowed(hold)) or not isinstance(cpu, dict):
        return None
    peak = cpu.get("tree_lend")
    if not isinstance(peak, (int, float)) or peak < 0:
        peak = cpu.get("tree_peak")
    if cpu.get("blind") or not isinstance(peak, (int, float)) or peak < 0:
        return None
    if msys_blind(cpu):
        return None
    if float(cpu.get("tree_covered_s") or 0) < LEND_WINDOW_S:
        return None
    return min(booked, math.ceil(peak + lend_margin(peak)))


def lending(shared: list[dict], now_s: float) -> dict | None:
    """What the holds lend: the totals `decide` checks a borrower against, or
    None when nothing may be lent (lending off, or no host-wide figure)."""
    cap = math.floor(lend_fraction() * CAPACITY_SLOTS)
    if cap <= 0:
        return None
    eff = booked = biggest = young = 0
    hosts: list[tuple[int, int]] = []
    for j in shared:
        b = int(j.get("slots") or 0)
        booked += b
        biggest = max(biggest, b)
        use = lender_use(j)
        eff += b if use is None else use
        age = hold_age_s(j, now_s)
        if age is None or age < LEND_WINDOW_S:
            young += b  # not yet (fully) in any host figure
        cpu = j.get("_cpu")
        if not isinstance(cpu, dict):
            continue
        peak, cores = cpu.get("host_peak"), cpu.get("host_cores")
        if (
            isinstance(peak, (int, float))
            and isinstance(cores, int)
            and cores > 0
            and float(cpu.get("host_covered_s") or 0) >= LEND_WINDOW_S
        ):
            hosts.append((math.ceil(peak + lend_margin(peak)), cores))
    if not hosts or eff >= booked:
        return None
    return {
        "eff": eff,
        "booked": booked,
        "base": max(CAPACITY_SLOTS, biggest),
        "cap": cap,
        "hosts": hosts,
        "young": young,
    }


def fill_room(head: dict, shared: list[dict]) -> tuple[int, float] | None:
    """(slots, GB) a draining head can never use, beside every hold already
    filled during a drain (``"fill": true``, whichever head it filled past;
    counting them all errs safe), or None: an exclusive or oversized head, or
    no room left in either. research/lock-backfill.md, 2026-12-09."""
    if head.get("slots") is None:
        return None  # exclusive: it needs every shared hold gone
    filled = [j for j in shared if j.get("fill") is True]
    slots = (
        CAPACITY_SLOTS
        - int(head.get("slots") or 0)
        - sum(int(j.get("slots") or 0) for j in filled)
    )
    mem = (
        CAPACITY_MEM_GB
        - float(head.get("mem") or 0)
        - sum(float(j.get("mem") or 0) for j in filled)
    )
    if slots <= 0 or mem <= 0:
        return None
    return slots, mem


def lend_rooms(lent: dict) -> dict[str, int]:
    """The slots a borrower could take now under each lending gate (cores,
    host, cap; `decide`), for ``status`` to show which one binds."""
    return {
        "cores": CAPACITY_SLOTS - lent["eff"],
        "host": min(n - h - lent["young"] for h, n in lent["hosts"]),
        "cap": lent["cap"] + lent["base"] - lent["booked"],
    }


def decide(
    queue: list[tuple[Path, dict]],
    me: Path,
    shared: list[dict],
    exclusive_held: bool,
    now_ns: int | None = None,
) -> tuple[str | None, str]:
    """Whether the waiter holding ticket ``me`` may start now.

    ``queue`` is the live tickets in order (``live_tickets``), ``shared`` the
    live shared holds, ``exclusive_held`` whether the exclusive lock exists.
    Returns ``("head", why)``, ``("backfill", why)``, ``("borrow", why)``
    (the head, on lent CPU), ``("backfill+borrow", why)`` or ``("fill",
    why)`` (past a draining head, into room it cannot use) to start and
    ``(None, why)`` to wait. Pure: the caller re-reads the queue and the holds
    under the mutex and asks again before it starts.
    """
    if exclusive_held:
        return None, "the exclusive lock"
    mine = next((info for t, info in queue if t == me), None)
    if mine is None:  # swept a moment ago: judge it from its own file
        try:
            mine = json.loads(me.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            mine = {}
    used = sum(int(j.get("slots") or 0) for j in shared)
    used_mem = sum(float(j.get("mem") or 0) for j in shared)
    free, free_mem = CAPACITY_SLOTS - used, CAPACITY_MEM_GB - used_mem
    now = time.time_ns() if now_ns is None else now_ns
    lent = lending(shared, now / 1e9)
    extra = 0  # slots admitted earlier in this decision (reservations)

    def fits(info: dict) -> bool:  # strictly within what is free now
        return (
            int(info.get("slots") or 0) <= free
            and float(info.get("mem") or 0) <= free_mem
        )

    def head_fits(info: dict) -> bool:
        if info.get("slots") is None:
            return not shared
        return not shared or fits(info)  # an oversized job runs alone

    def borrows(info: dict) -> bool:
        """Fits on lent CPU: memory at booked figures, cores against the
        lenders' effective use, every host figure and the overbooking cap."""
        if lent is None or info.get("slots") is None or info.get("lend") is not True:
            return False
        s = int(info.get("slots") or 0)
        if float(info.get("mem") or 0) > free_mem:
            return False
        if lent["eff"] + extra + s > CAPACITY_SLOTS:
            return False
        if any(h + lent["young"] + extra + s > n for h, n in lent["hosts"]):
            return False
        return max(0, lent["booked"] + extra + s - lent["base"]) <= lent["cap"]

    if not queue or queue[0][0] == me:
        if head_fits(mine):
            return "head", "head of the queue"
        if borrows(mine):
            return "borrow", "head of the queue, on lent CPU"
        return None, "shared jobs to fit"
    head, head_info = queue[0]
    if is_critical(head):
        return None, f"critical head {head.name} (no backfill past it)"
    limit = drain_limit_s(head_info)
    waited = waited_s(head, now)
    if waited >= limit:
        draining = f"head {head.name}, past its {limit / 60:g} min drain limit"
        if head_fits(head_info) or borrows(head_info):
            return None, f"{draining}, which fits"
        room = fill_room(head_info, shared) if limit > 0 else None
        if room is None or mine.get("slots") is None or mine.get("fill") is not True:
            return None, f"{draining} (draining)"
        # Fill (research/lock-backfill.md, 2026-12-09): start only into room
        # the head can never need. Holds filled during any drain, this one
        # and every earlier fill-aware ticket that would start too must fit
        # beside the head's whole booking, so the head starts at the latest
        # when every hold that ran before its drain has ended, as without it.
        slots_room, mem_room = room

        def fills(info: dict) -> bool:
            return (
                fits(info)
                and int(info.get("slots") or 0) <= slots_room
                and float(info.get("mem") or 0) <= mem_room
            )

        for t, info in queue[1:]:
            if t == me:
                break
            if info.get("fill") is not True or info.get("slots") is None:
                continue  # a ticket that never fills: it waits for the head
            if fills(info):
                free -= int(info["slots"])
                free_mem -= float(info.get("mem") or 0)
                slots_room -= int(info["slots"])
                mem_room -= float(info.get("mem") or 0)
        if fills(mine):
            return "fill", (
                f"filling past head {head.name} during its drain "
                f"(room the head cannot use: {slots_room} slots, {mem_room:g} GB)"
            )
        return None, f"{draining} (draining; no room it cannot use)"
    if head_fits(head_info):
        return None, f"head {head.name}, which fits"
    if borrows(head_info):
        return None, f"head {head.name}, which fits on lent CPU"
    if mine.get("slots") is None:
        return None, f"head {head.name} (exclusive tickets do not backfill)"
    # Earlier backfill-aware shared tickets that fit go first: reserve their room.
    for t, info in queue[1:]:
        if t == me:
            break
        if "drain_s" not in info or info.get("slots") is None:
            continue  # an older helper starts only at the head; exclusive cannot
        if fits(info) or borrows(info):
            free -= int(info["slots"])
            free_mem -= float(info.get("mem") or 0)
            extra += int(info["slots"])
    why = f"past head {head.name} (waited {waited / 60:.0f} of {limit / 60:g} min)"
    if fits(mine):
        return "backfill", f"backfilling {why}"
    if borrows(mine):
        return "backfill+borrow", f"backfilling on lent CPU {why}"
    return None, f"head {head.name} (no room to backfill)"


def read_cpu(d: Path, slot_file: Path) -> dict | None:
    """A hold's own fresh CPU measurement (its sidecar), or None: missing,
    older than ``METER_STALE_S``, unreadable or being replaced."""
    f = cpu_dir(d) / slot_file.name
    if not _fresh(f, METER_STALE_S):
        return None
    try:
        info = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return info if isinstance(info, dict) else None


def read_late(d: Path, slot_file: Path) -> dict | None:
    """A hold's late lending flag (``lend``), or None: none or unreadable."""
    try:
        info = json.loads((lend_dir(d) / slot_file.name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return info if isinstance(info, dict) else None


def live_shared(
    d: Path, stale_s: float = STALE_TICKET_S, sweep: bool = True
) -> list[dict]:
    """The live shared holds; each carries its fresh CPU measurement under
    ``_cpu`` and its late lending flag under ``_late`` when it has them (in
    memory only, never written back). Dead and stale holds are skipped, and
    with ``sweep`` (waiters) removed with their sidecars and flags; ``status``
    passes ``sweep=False`` and removes nothing."""
    jobs: list[dict] = []
    sd = slots_dir(d)
    if not sd.exists():
        return jobs
    live: set[str] = set()
    for f in sd.glob("*.json"):
        try:
            info = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            live.add(f.name)  # being written: keep its sidecar
            continue
        dead = info.get("system") == system() and not pid_alive(int(info["pid"]))
        if dead or not _fresh(f, stale_s):
            if sweep:
                _unlink(f, tries=1)
                _unlink(cpu_dir(d) / f.name, tries=1)
                _unlink(lend_dir(d) / f.name, tries=1)
            continue
        live.add(f.name)
        cpu = read_cpu(d, f)
        if cpu is not None:
            info["_cpu"] = cpu
        late = read_late(d, f)
        if late is not None:
            info["_late"] = late
        jobs.append(info)
    # Sidecars and flags of holds that are gone, and torn temporary files.
    for cd in (cpu_dir(d), lend_dir(d)) if sweep else ():
        if cd.exists():
            for f in cd.iterdir():
                name = f.name if f.suffix == ".json" else ""
                if name not in live and not _fresh(f, stale_s):
                    _unlink(f, tries=1)
    return jobs


class _Mutex:
    """A short critical section around the fit check and the registration."""

    def __init__(self, d: Path) -> None:
        self.m = mutex_dir(d)

    def __enter__(self) -> _Mutex:  # noqa: PYI034
        self.m.parent.mkdir(parents=True, exist_ok=True)
        t0 = time.time()
        while True:
            try:
                self.m.mkdir()
                return self
            except PermissionError:
                # Windows: the previous holder's rmdir is still pending (WinError
                # 5); it is about to be free, so wait like for a held mutex.
                pass
            except FileExistsError:
                if not _fresh(self.m, 30.0):  # left by a crashed holder
                    try:
                        self.m.rmdir()
                    except OSError:
                        pass
            if time.time() - t0 > 120:
                raise TimeoutError(f"heavy_lock: mutex {self.m} held for 120 s")
            time.sleep(0.05)

    def __exit__(self, *exc: object) -> None:
        # Retry a Windows sharing violation (a waiter's stat of the mutex) as
        # `release` does; otherwise the mutex is left for 30 s.
        for attempt in range(200):
            try:
                self.m.rmdir()
                return
            except PermissionError:
                if attempt < 199:
                    time.sleep(0.01)
            except OSError:
                return


def _register_shared(
    d: Path,
    command: list[str],
    slots: int,
    mem: float,
    backfill: bool = False,
    lend: bool = True,
    borrow: int = 0,
    fill: bool = False,
) -> Path:
    sd = slots_dir(d)
    sd.mkdir(parents=True, exist_ok=True)
    f = sd / f"{system()}-{os.getpid()}-{time.time_ns()}.json"
    info = {
        "system": system(),
        "host": socket.gethostname(),
        "pid": os.getpid(),
        "slots": slots,
        "mem": mem,
        "command": " ".join(command),
        "start": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    if backfill:
        info["backfill"] = True
    if fill:
        info["fill"] = True  # started during a drain: counted by `fill_room`
    # research/lock-lend.md: whether the hold may lend (never after borrowing),
    # and how many of its slots were beyond the booked room when it started.
    info["lend"] = bool(lend) and borrow <= 0
    if borrow > 0:
        info["borrow"] = int(borrow)
    f.write_text(json.dumps(info), encoding="utf-8")
    return f


def _wait(
    d: Path,
    command: list[str],
    poll: float,
    slots: int | None,
    mem: float,
    priority: str = "normal",
    drain_s: float | None = None,
    lend: bool = True,
) -> Path | None:
    # Under the mutex, so a ticket is either seen by a waiter's check below or
    # taken after that waiter's acquire attempt, never in between.
    with _Mutex(d):
        ticket = take_ticket(d, slots, mem, priority, drain_s, lend)
    stale_s = max(STALE_TICKET_S, 3 * poll)
    last = None
    try:
        while True:
            os.utime(ticket)
            verdict, why = decide(
                live_tickets(d, stale_s), ticket, live_shared(d, stale_s), d.exists()
            )
            if verdict is not None or (d.exists() and stale(d)):
                with _Mutex(d):
                    if stale(d):
                        print(
                            f"heavy_lock: removing stale lock ({describe(read_owner(d))})",
                            file=sys.stderr,
                        )
                        try:
                            release(d)
                        except OSError:
                            pass
                    # Decide again from a fresh read under the mutex: a ticket
                    # that sorts first (a critical one, or any taken while this
                    # waiter was descheduled) must win (issue 31), and two
                    # backfillers must not both take the same free room.
                    holds = live_shared(d, stale_s)
                    verdict, why = decide(
                        live_tickets(d, stale_s), ticket, holds, d.exists()
                    )
                    if verdict is not None and slots is None:
                        if try_acquire(d, command):
                            return None
                    elif verdict is not None:
                        if verdict != "head":
                            print(f"heavy_lock: {why}", file=sys.stderr, flush=True)
                        booked = sum(int(j.get("slots") or 0) for j in holds)
                        borrow = 0
                        if "borrow" in verdict:
                            borrow = slots - max(0, CAPACITY_SLOTS - booked)
                        return _register_shared(
                            d,
                            command,
                            slots,
                            mem,
                            backfill=verdict in ("backfill", "backfill+borrow"),
                            lend=lend,
                            borrow=max(1, borrow) if "borrow" in verdict else 0,
                            fill=verdict == "fill",
                        )
            state = describe(read_owner(d)) if d.exists() else why
            if state != last:
                print(f"heavy_lock: waiting for {state}", file=sys.stderr, flush=True)
                last = state
            time.sleep(poll)
    finally:
        _unlink(ticket)


def acquire(
    d: Path,
    command: list[str],
    poll: float,
    priority: str = "normal",
    drain_s: float | None = None,
) -> None:
    """Take the whole host (the original behaviour). Never borrows or lends."""
    _wait(d, command, poll, None, 0.0, priority, drain_s)


def acquire_shared(
    d: Path,
    command: list[str],
    poll: float,
    slots: int,
    mem: float,
    priority: str = "normal",
    drain_s: float | None = None,
    lend: bool = True,
) -> Path:
    """Take ``slots`` threads and ``mem`` GB; returns the job's heartbeat file.
    ``lend=False`` (``run --no-lend``): the hold never lends, the ticket never
    borrows."""
    f = _wait(d, command, poll, slots, mem, priority, drain_s, lend)
    assert f is not None
    return f


def sustained(
    samples: list[tuple[float, float]],
    window_s: float = LEND_WINDOW_S,
    span_s: float = LEND_SPAN_S,
) -> tuple[float | None, float]:
    """(peak, covered seconds) of cumulative CPU-seconds samples ``(t, total)``.

    The peak is the highest mean rate over any stretch of at least ``span_s``
    whose ends lie within the last ``window_s`` (plus the one sample before
    it, so a full history covers the whole window); None when no stretch is
    long enough. A total that falls (a process left the tree) counts as 0.
    """
    if not samples:
        return None, 0.0
    last = samples[-1][0]
    start = 0
    for i, (t, _) in enumerate(samples):
        if t <= last - window_s:
            start = i
    kept = samples[start:]
    covered = last - kept[0][0]
    peak: float | None = None
    j = -1
    for i in range(len(kept)):
        while j + 1 < i and kept[i][0] - kept[j + 1][0] >= span_s:
            j += 1
        if j < 0:
            continue
        dt = kept[i][0] - kept[j][0]
        rate = max(0.0, kept[i][1] - kept[j][1]) / dt
        peak = rate if peak is None else max(peak, rate)
    return peak, covered


def _proc_tree_cpu(root: int) -> tuple[float, set[str]] | None:
    """Linux: CPU seconds of ``root``'s live tree, children it has reaped
    included (utime + stime + cutime + cstime), and the tree's names."""
    proc = Path("/proc")
    if not proc.is_dir():
        return None
    tick = os.sysconf("SC_CLK_TCK")
    table: dict[int, tuple[int, float]] = {}
    names: dict[int, str] = {}
    for stat in proc.glob("[0-9]*/stat"):
        try:
            text = stat.read_text()
            head, tail = text.rsplit(")", 1)
            f = tail.split()
            pid = int(stat.parent.name)
            table[pid] = (int(f[1]), sum(int(x) for x in f[11:15]) / tick)
            names[pid] = head.split("(", 1)[1].lower()
        except (OSError, IndexError, ValueError):
            continue
    tree = _job_tree(table, root)
    if not tree:
        return None
    return sum(table[p][1] for p in tree), {names[p] for p in tree if p in names}


def _proc_host_cpu() -> tuple[float, int] | None:
    """Linux: busy CPU seconds of the whole system (all but idle and iowait)."""
    try:
        line = Path("/proc/stat").read_text().splitlines()[0].split()
        ticks = [int(x) for x in line[1:9]]
    except (OSError, IndexError, ValueError):
        return None
    busy = sum(ticks) - ticks[3] - ticks[4]
    return busy / os.sysconf("SC_CLK_TCK"), os.cpu_count() or 0


def _win_host_cpu() -> tuple[float, int] | None:
    """Windows: busy CPU seconds of the host, WSL's VM included (measured on
    glacier 2026-11-29, research/lock-lend.md)."""
    import ctypes
    from ctypes import wintypes

    idle, kernel, user = (wintypes.FILETIME() for _ in range(3))
    if not ctypes.windll.kernel32.GetSystemTimes(
        ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)
    ):
        return None

    def sec(t) -> float:
        return ((t.dwHighDateTime << 32) | t.dwLowDateTime) / 1e7

    return sec(kernel) + sec(user) - sec(idle), os.cpu_count() or 0


def _k32():
    """kernel32 with this module's job calls typed (a private instance)."""
    import ctypes
    from ctypes import wintypes as w

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    ptr = ctypes.c_void_p
    info = ctypes.c_int
    for name, restype, args in (
        ("CreateJobObjectW", w.HANDLE, (ptr, w.LPCWSTR)),
        ("OpenJobObjectW", w.HANDLE, (w.DWORD, w.BOOL, w.LPCWSTR)),
        ("AssignProcessToJobObject", w.BOOL, (w.HANDLE, w.HANDLE)),
        ("IsProcessInJob", w.BOOL, (w.HANDLE, w.HANDLE, ptr)),
        ("SetInformationJobObject", w.BOOL, (w.HANDLE, info, ptr, w.DWORD)),
        ("QueryInformationJobObject", w.BOOL, (w.HANDLE, info, ptr, w.DWORD, ptr)),
        ("GetCurrentProcess", w.HANDLE, ()),
        ("OpenProcess", w.HANDLE, (w.DWORD, w.BOOL, w.DWORD)),
        ("GetProcessTimes", w.BOOL, (w.HANDLE, ptr, ptr, ptr, ptr)),
        ("GetExitCodeProcess", w.BOOL, (w.HANDLE, ptr)),
        ("CloseHandle", w.BOOL, (w.HANDLE,)),
    ):
        f = getattr(k, name)
        f.restype, f.argtypes = restype, args
    return k


def job_name(pid: int) -> str | None:
    """The name of the measuring Job Object of the ``run`` with this pid: its
    pid and creation time (pids are reused), so ``status`` can open it without
    a new key in the slot file or owner.json. None: no such process."""
    import ctypes
    from ctypes import wintypes

    k = _k32()
    h = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return None
    t = [wintypes.FILETIME() for _ in range(4)]
    try:
        if not k.GetProcessTimes(h, *(ctypes.byref(x) for x in t)):
            return None
    finally:
        k.CloseHandle(h)
    born = (t[0].dwHighDateTime << 32) | t[0].dwLowDateTime
    return f"Global\\rang-heavy-{pid}-{born}"


class _JobView:
    """Read access to a Job Object. Its accounting keeps the CPU of processes
    that have exited, and membership does not depend on live parents."""

    def __init__(self, k, h) -> None:
        self.k, self.h = k, h

    def close(self) -> None:
        self.k.CloseHandle(self.h)

    def cpu(self) -> float | None:
        import ctypes
        from ctypes import wintypes

        class Acct(ctypes.Structure):
            _fields_ = (
                ("TotalUserTime", ctypes.c_longlong),
                ("TotalKernelTime", ctypes.c_longlong),
                ("ThisPeriodTotalUserTime", ctypes.c_longlong),
                ("ThisPeriodTotalKernelTime", ctypes.c_longlong),
                ("TotalPageFaultCount", wintypes.DWORD),
                ("TotalProcesses", wintypes.DWORD),
                ("ActiveProcesses", wintypes.DWORD),
                ("TotalTerminatedProcesses", wintypes.DWORD),
            )

        a = Acct()
        if not self.k.QueryInformationJobObject(
            self.h, 1, ctypes.byref(a), ctypes.sizeof(a), None
        ):
            return None
        return (a.TotalUserTime + a.TotalKernelTime) / 1e7

    def pids(self) -> set[int] | None:
        """The live members, or None when they cannot be read."""
        import ctypes
        from ctypes import wintypes

        n = 4096

        class Ids(ctypes.Structure):
            _fields_ = (
                ("Assigned", wintypes.DWORD),
                ("InList", wintypes.DWORD),
                ("Ids", ctypes.c_size_t * n),
            )

        ids = Ids()
        if not self.k.QueryInformationJobObject(
            self.h, 3, ctypes.byref(ids), ctypes.sizeof(ids), None
        ):
            return None
        return {int(ids.Ids[i]) for i in range(min(ids.InList, n))}


def open_job(pid: int) -> _JobView | None:
    """The measuring job of the ``run`` with this pid, for reading; None off
    Windows, for a hold of an older copy, or when it cannot be opened."""
    if sys.platform != "win32":
        return None
    name = job_name(pid)
    if name is None:
        return None
    k = _k32()
    h = k.OpenJobObjectW(0x4, False, name)  # JOB_OBJECT_QUERY
    return _JobView(k, h) if h else None


class _WinJob(_JobView):
    """Puts this process, and so everything it starts, into two nested Job
    Objects (research/lock-msys.md) and reads the outer one.

    The inner job allows breakaway: a child that asks to leave its job
    (CREATE_BREAKAWAY_FROM_JOB) may, instead of failing to start. The outer job
    has no limits, so the child leaves the inner job only and stays counted.
    With the inner job alone (until 2026-12-02) every program Git Bash started
    went uncounted: msys asks for breakaway whenever its job allows it. Neither
    job sets kill-on-close: what outlives ``run`` keeps running."""

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes

        class Basic(ctypes.Structure):
            _fields_ = (
                ("PerProcessUserTimeLimit", ctypes.c_longlong),
                ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            )

        class Extended(ctypes.Structure):
            _fields_ = (
                ("Basic", Basic),
                ("IoCounters", ctypes.c_ulonglong * 6),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            )

        k = _k32()
        me = k.GetCurrentProcess()

        def fail(what: str) -> OSError:
            return OSError(f"{what} failed (error {ctypes.get_last_error()})")

        outer = k.CreateJobObjectW(None, job_name(os.getpid()))
        if not outer:
            raise fail("CreateJobObjectW")
        super().__init__(k, outer)
        if self._holds_me():  # a second run() or Meter() in this process
            return
        inner = k.CreateJobObjectW(None, None)
        # JOB_OBJECT_LIMIT_BREAKAWAY_OK, an extended limit (class 9).
        ext = Extended(Basic=Basic(LimitFlags=0x800))
        if not inner or not k.SetInformationJobObject(
            inner, 9, ctypes.byref(ext), ctypes.sizeof(ext)
        ):
            err = fail("creating the inner job")
            self.close()
            raise err
        if not k.AssignProcessToJobObject(outer, me) or not self._holds_me():
            err = fail("AssignProcessToJobObject")
            k.CloseHandle(inner)
            self.close()
            raise err
        if not k.AssignProcessToJobObject(inner, me):
            # Still measured; only a child asking for breakaway is affected.
            print(
                f"heavy_lock: {fail('assigning the inner job')}; a child that asks "
                "to leave its job will not start",
                file=sys.stderr,
                flush=True,
            )

    def _holds_me(self) -> bool:
        import ctypes

        yes = ctypes.c_int(0)
        ok = self.k.IsProcessInJob(
            self.k.GetCurrentProcess(), self.h, ctypes.byref(yes)
        )
        return bool(ok and yes.value)


def hold_job() -> _WinJob | None:
    """This process's measuring job on Windows (made on the first call), or
    None with a line on stderr: then ``status`` falls back to the parent walk
    and the hold lends nothing."""
    if sys.platform != "win32":
        return None
    try:
        return _WinJob()
    except Exception as e:  # noqa: BLE001  never a failed job
        print(
            f"heavy_lock: no Job Object for this hold ({e}); status reads its "
            "parent tree only and it lends nothing",
            file=sys.stderr,
            flush=True,
        )
        return None


class Meter:
    """A hold's own CPU use and the host's, sampled at every heartbeat
    (research/lock-lend.md). Every failure leaves a figure out (None), and a
    hold without its figures lends nothing."""

    gone = 0.0  # CPU seconds of processes that left the tree (see `sample`)

    def __init__(self, root: int | None = None) -> None:
        # root: another process's tree (``lend``'s late meter, /proc only).
        self.root = os.getpid() if root is None else root
        self.tree: list[tuple[float, float]] = []
        self.host: list[tuple[float, float]] = []
        self.cores = 0
        self.blind: str | None = None
        self.job: _WinJob | None = None
        self.tree_ok = True
        if sys.platform == "win32" and root is not None:
            self.tree_ok = False  # a Job Object cannot adopt a running tree
        elif sys.platform == "win32":
            self.job = hold_job()
            self.tree_ok = self.job is not None
        elif not Path("/proc").is_dir():
            self.tree_ok = False

    def _tree_cpu(self) -> float | None:
        if not self.tree_ok:
            return None
        if self.job is not None:
            cpu = self.job.cpu()
            pids = self.job.pids()
            table = _win_snapshot()
            if cpu is None or pids is None or not table:
                return None  # without the names, blindness is unknown too
            names = {v[1] for p, v in table.items() if p in pids}
        else:
            got = _proc_tree_cpu(self.root)
            if got is None:
                return None
            cpu, names = got
        hit = sorted(names & BLIND_NAMES)
        if hit and self.blind is None:
            self.blind = f"{hit[0]} in the tree"  # for the rest of its life
        return cpu

    def sample(self, now: float | None = None) -> None:
        t = time.monotonic() if now is None else now
        cpu = self._tree_cpu()
        if cpu is None:
            # A missing reading must not lend on the figures before it: the
            # window starts again.
            self.tree.clear()
        else:
            # A process that leaves the tree (a Linux orphan reaped by init)
            # takes its past CPU with it; that CPU was used all the same.
            if self.tree and cpu + self.gone < self.tree[-1][1]:
                self.gone = self.tree[-1][1] - cpu
            self.tree.append((t, cpu + self.gone))
        host = _win_host_cpu() if sys.platform == "win32" else _proc_host_cpu()
        if host is not None:
            self.host.append((t, host[0]))
            self.cores = host[1]
        keep = LEND_WINDOW_S + 4 * METER_EVERY_S
        for series in (self.tree, self.host):
            while len(series) > 2 and series[-1][0] - series[1][0] > keep:
                series.pop(0)

    def record(self) -> dict:
        tree_peak, tree_cov = sustained(self.tree)
        tree_lend, _ = sustained(self.tree, span_s=LEND_TREE_SPAN_S)
        host_peak, host_cov = sustained(self.host)
        return {
            "system": system(),
            "window_s": LEND_WINDOW_S,
            "span_s": LEND_SPAN_S,
            "tree_peak": None if tree_peak is None else round(tree_peak, 3),
            # Additive: older copies read only tree_peak (see lender_use).
            "tree_lend": None if tree_lend is None else round(tree_lend, 3),
            "tree_lend_span_s": LEND_TREE_SPAN_S,
            "tree_covered_s": round(tree_cov, 1),
            "host_peak": None if host_peak is None else round(host_peak, 3),
            "host_covered_s": round(host_cov, 1),
            "host_cores": self.cores,
            "blind": self.blind if self.tree_ok else "no tree measurement here",
            "job": JOB_MARK if self.job is not None else None,
        }


def write_cpu(d: Path, slot_file: Path, record: dict) -> bool:
    """Replace the hold's sidecar atomically; on failure (a reader holds it
    on Windows) leave it, so it goes stale rather than torn."""
    cd = cpu_dir(d)
    target = cd / slot_file.name
    tmp = cd / f"{slot_file.name}.tmp{os.getpid()}"
    try:
        cd.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(record), encoding="utf-8")
    except OSError:
        return False
    for attempt in range(5):
        if attempt:
            time.sleep(0.05)
        try:
            os.replace(tmp, target)
            return True
        except OSError:
            pass
    _unlink(tmp, tries=1)
    return False


def _heartbeat(
    path: Path,
    stop: threading.Event,
    every: float,
    meter: Meter | None = None,
    d: Path | None = None,
) -> None:
    """Keep the hold's slot file fresh; measure it when ``meter`` is given.
    A failing measurement stops measuring (its sidecar goes stale, so nothing
    is lent), never the heartbeat: a stale slot file would drop the hold's
    booking from every other waiter's count."""
    try:
        if meter is not None:
            meter.sample()
    except Exception:  # noqa: BLE001
        meter = None
    while not stop.wait(every):
        try:
            os.utime(path)
        except OSError:
            return
        if meter is not None and d is not None:
            try:
                meter.sample()
                write_cpu(d, path, meter.record())
            except Exception:  # noqa: BLE001
                meter = None


HELD_VAR = "RANG_HEAVY_LOCK_HELD"


def held(environ=None) -> tuple[int, float] | None:
    """(slots, mem GB) of the hold this process runs inside, or None."""
    value = (os.environ if environ is None else environ).get(HELD_VAR, "")
    try:
        slots, mem = value.split(":")
        return int(slots), float(mem)
    except ValueError:
        return None


def nested_note(who: str, slots: int, mem: float, environ=None) -> bool:
    """Print the one-line note (and a warning when the request exceeds the
    hold) if this process already runs inside a heavy-lock hold."""
    hold = held(environ)
    if hold is None:
        return False
    print(
        f"{who}: already inside a heavy-lock hold ({hold[0]} slots, {hold[1]:g} GB, "
        f"{HELD_VAR}); running without queueing again",
        file=sys.stderr,
        flush=True,
    )
    if slots > hold[0] or mem > hold[1]:
        print(
            f"{who}: warning: asked for {slots} slots, {mem:g} GB, more than the "
            "hold; running anyway (queueing again would deadlock)",
            file=sys.stderr,
            flush=True,
        )
    return True


PID_VAR = "RANG_HEAVY_LOCK_PID"
# Thread pools capped to the booking (issue #67, research/lock-threads.md).
THREAD_VARS = (
    "RAYON_NUM_THREADS",
    "OMP_NUM_THREADS",
    "MKL_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
)
THREADS_SET_VAR = "RANG_HEAVY_THREADS_SET"


def lock_set(environ=None) -> dict[str, str]:
    """``{name: value}`` the lock exported (``RANG_HEAVY_THREADS_SET``) and
    the environment still carries unchanged."""
    env = os.environ if environ is None else environ
    out = {}
    for item in env.get(THREADS_SET_VAR, "").split(","):
        name, _, value = item.partition("=")
        if name in THREAD_VARS and value and env.get(name) == value:
            out[name] = value
    return out


def exclusive_threads() -> int:
    """Threads an exclusive hold's command gets: what the lock books."""
    return max(1, min(CAPACITY_SLOTS, os.cpu_count() or CAPACITY_SLOTS))


def cap_threads(env: dict, threads: int) -> list[str]:
    """Set each of THREAD_VARS to ``threads`` in ``env`` where it is unset
    (or set by an outer lock), list them in THREADS_SET_VAR; return the names."""
    outer = lock_set(env)
    names = []
    for name in THREAD_VARS:
        if not env.get(name, "").strip() or name in outer:
            env[name] = str(int(threads))
            names.append(name)
    kept = {n: v for n, v in outer.items() if n not in names}
    pairs = [f"{n}={env[n]}" for n in names] + [f"{n}={v}" for n, v in kept.items()]
    if pairs:
        env[THREADS_SET_VAR] = ",".join(pairs)
    else:
        env.pop(THREADS_SET_VAR, None)
    return names


_THREADS_ARG = re.compile(r"^(?:--?)?(?:[\w-]+\.)*threads=(\d+)$")


def over_booking(command: list[str], threads: int, environ=None) -> list[str]:
    """Cheap start-time checks: thread settings above the hold's ``threads``
    (inherited variables, ``-j N``, ``-jN``, ``threads=N`` overrides)."""
    env = os.environ if environ is None else environ
    mine = lock_set(env)
    found = []
    for name in THREAD_VARS:
        value = env.get(name, "").strip()
        if name not in mine and value.isdigit() and int(value) > threads:
            found.append(f"{name}={value}")
    for i, arg in enumerate(command):
        n = None
        follows = command[i + 1] if i + 1 < len(command) else ""
        if arg in ("-j", "-threads", "--threads") and follows.isdigit():
            n = int(follows)
        elif arg.startswith("-j") and arg[2:].isdigit():
            n = int(arg[2:])
        else:
            m = _THREADS_ARG.match(arg)
            n = int(m.group(1)) if m else None
        if n is not None and n > threads:
            found.append(f"{arg} {n}" if arg.lstrip("-") in ("j", "threads") else arg)
    return found


def warn_over(command: list[str], threads: int, environ=None) -> None:
    found = over_booking(command, threads, environ)
    if found:
        print(
            f"heavy_lock: warning: {', '.join(found)} exceeds the hold's "
            f"{threads} threads; it runs as asked, and `status` will show it "
            "CPU OVER",
            file=sys.stderr,
            flush=True,
        )


def _child_env(slots: int, mem: float, threads: int | None = None) -> dict:
    env = dict(os.environ)
    env[HELD_VAR] = f"{slots}:{mem:g}"
    capped = cap_threads(env, slots if threads is None else threads)
    # The hold's pid, for `status` to find its processes inside WSL (a hold
    # launched through wsl.exe shows ~0 cores on the Windows side). WSLENV
    # carries it, and only it, across into WSL.
    env[PID_VAR] = str(os.getpid())
    if sys.platform == "win32":
        names = [v for v in env.get("WSLENV", "").split(":") if v]
        extra = [PID_VAR, *capped, *([THREADS_SET_VAR] if capped else [])]
        for var in extra:
            if not any(v.split("/")[0] == var for v in names):
                names.append(var)
        env["WSLENV"] = ":".join(names)
    return env


LEFTOVER_S = 10.0  # after a clean exit, how long the hold waits for leftovers
FORWARDED = ("SIGTERM", "SIGINT", "SIGHUP")


def group_alive(pgid: int) -> bool:
    """POSIX: whether any process is left in process group ``pgid``."""
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _signal_group(pgid: int, sig: int) -> None:
    try:
        os.killpg(pgid, sig)
    except OSError:
        pass


def held_call(child: list[str], env: dict, leftover_s: float = LEFTOVER_S) -> int:
    """Run the held command and return its exit code, keeping the hold until
    its whole process tree has stopped (2026-11-30, research/lock-lend.md).

    POSIX: the command gets its own process group. SIGTERM, SIGINT and
    SIGHUP sent to ``run`` (those it does not ignore: under ``nohup`` SIGHUP
    stays ignored) are forwarded to that group (a second one is sent
    as SIGKILL), and ``run`` returns, releasing the hold, only once the
    group is empty. If the command's root dies of a signal (the OOM killer,
    a ``kill`` of the root alone), the rest of its group gets SIGTERM and
    the hold is kept until it has gone. After a clean exit, processes left
    in the group get ``leftover_s`` to finish, then a warning and the
    release. Before this, a ``kill`` of ``run`` ended it at once and left
    the tree running outside any hold. ``kill -9`` of ``run`` itself cannot
    be caught: stop the job with ``kill -- -<pgid>`` (the command's pid).
    Windows keeps ``subprocess.call``: a killed ``run`` there still leaves
    its tree running (the Job Object does not set kill-on-close, which would
    also end servers a build leaves behind, such as sccache's)."""
    if os.name != "posix":
        return subprocess.call(child, env=env)
    kw: dict = {"start_new_session": True}
    if sys.version_info >= (3, 11):
        kw = {"process_group": 0}
    p = subprocess.Popen(child, env=env, **kw)
    pgid = p.pid
    got: list[int] = []

    def forward(signum, frame) -> None:
        got.append(signum)
        _signal_group(pgid, signal.SIGKILL if len(got) > 1 else signum)

    sigs = [getattr(signal, n) for n in FORWARDED if hasattr(signal, n)]
    old = {}
    if threading.current_thread() is threading.main_thread():
        for sg in sigs:  # a signal ignored here (nohup's SIGHUP) stays ignored
            if signal.getsignal(sg) is not signal.SIG_IGN:
                old[sg] = signal.signal(sg, forward)
    try:
        rc = p.wait()
        if rc < 0 and not got:  # the root alone was killed: stop the rest
            _signal_group(pgid, signal.SIGTERM)
        deadline = time.monotonic() + leftover_s
        noted = False
        while group_alive(pgid):
            if not got and rc >= 0 and time.monotonic() > deadline:
                print(
                    f"heavy_lock: releasing the hold; processes of the job are "
                    f"left running in process group {pgid}",
                    file=sys.stderr,
                    flush=True,
                )
                break
            if not noted and (got or rc < 0):
                print(
                    f"heavy_lock: keeping the hold until the job's process group "
                    f"{pgid} has exited",
                    file=sys.stderr,
                    flush=True,
                )
                noted = True
            time.sleep(0.2)
    finally:
        for sg, h in old.items():
            signal.signal(sg, h)
    return rc


def run(
    command: list[str],
    poll: float,
    slots: int | None = None,
    mem: float = 0.0,
    priority: str = "normal",
    drain_s: float | None = None,
    no_lend: bool = False,
) -> int:
    if slots is None:
        want = (CAPACITY_SLOTS, CAPACITY_MEM_GB)
    else:
        want = (slots, mem)
    try:
        # Before any queueing: a command that cannot start takes no place.
        child = niced(resolve_child(command))
    except ChildNotFound as e:
        print(f"heavy_lock: cannot run the command: {e}", file=sys.stderr, flush=True)
        return 127
    if nested_note("heavy_lock", *want):
        return subprocess.call(child)
    warn_over(command, exclusive_threads() if slots is None else slots)
    d = lock_dir()
    if slots is not None:
        hb = acquire_shared(
            d, command, poll, slots, mem, priority, drain_s, lend=not no_lend
        )
        # A hold that may lend measures itself (research/lock-lend.md); a
        # --no-lend hold is left alone, so a timed job has no meter beside it.
        meter = None
        if not no_lend:
            try:
                meter = Meter()
            except Exception:  # noqa: BLE001  no meter, never a failed job
                meter = None
        else:
            hold_job()  # for `status` only: nothing samples it here
        stop = threading.Event()
        beat = threading.Thread(
            target=_heartbeat, args=(hb, stop, METER_EVERY_S, meter, d), daemon=True
        )
        beat.start()
        try:
            return held_call(child, env=_child_env(slots, mem))
        finally:
            stop.set()
            beat.join(timeout=5)
            _unlink(cpu_dir(d) / hb.name)
            _unlink(hb)
    wsl_lock = None
    if sys.platform != "win32":
        import fcntl

        wsl_lock = open(Path.home() / ".rang-heavy.lock", "a")  # noqa: SIM115
        fcntl.flock(wsl_lock, fcntl.LOCK_EX)
    acquire(d, command, poll, priority, drain_s)
    hold_job()
    try:
        return held_call(child, env=_child_env(*want, exclusive_threads()))
    finally:
        release(d)
        if wsl_lock is not None:
            wsl_lock.close()


# --- late lending: `lend <pid|ticket>` (research/lock-lend.md, 2026-11-30) ----


def _write_json(path: Path, info: dict) -> None:
    """Replace ``path`` atomically (a temporary sibling no glob matches)."""
    tmp = path.with_name(f"{path.name}.tmp{os.getpid()}")
    tmp.write_text(json.dumps(info), encoding="utf-8")
    os.replace(tmp, path)


def _running(pid: int) -> bool:
    """``pid_alive``, a zombie (exited, not yet reaped) counting as gone."""
    if pid <= 0 or not pid_alive(pid):
        return False
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return True
    return stat.rsplit(")", 1)[-1].split()[:1] != ["Z"]


def find_hold(d: Path, ref: str) -> list[Path]:
    """The slot files of shared holds matching ``ref``: a pid of this system,
    or a slot file's name or stem (as the lock directory shows them)."""
    sd = slots_dir(d)
    if not sd.exists():
        return []
    hits = []
    for f in sorted(sd.glob("*.json")):
        if ref in (f.name, f.stem):
            hits.append(f)
            continue
        if not ref.isdigit():
            continue
        try:
            info = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if info.get("system") == system() and int(info.get("pid", -1)) == int(ref):
            hits.append(f)
    return hits


def _meter_command(d: Path, name: str, every: float) -> list[str]:
    cmd = [sys.executable, str(Path(__file__).resolve()), "_meter", name]
    cmd += ["--every", f"{every:g}", "--dir", str(d)]
    if sys.platform != "win32" and shutil.which("nice"):
        pre = ["nice", "-n", "19"]
        if shutil.which("ionice"):
            pre += ["ionice", "-c3"]
        cmd = pre + cmd
    return cmd


def lend_on(d: Path, ref: str, every: float = METER_EVERY_S) -> int:
    """Make a running shared hold lend its measured idle CPU from now on.

    Writes the late flag ``heavy-lend/<slot file>`` (``"lend": true``), marks
    the slot file ``"lend": true, "lend_late": <UTC>`` for waiters of the
    previous copy (which read only the slot file), and starts a detached meter
    (``_meter``) on the hold's pid that writes the usual ``heavy-cpu`` sidecar
    and exits with the hold. Memory is never lent; lending follows the usual
    rules, so nothing is lent before the meter covers ``LEND_WINDOW_S``.
    """
    if not Path("/proc").is_dir():
        print(
            "heavy_lock lend: needs /proc to measure another process's tree "
            "(Linux or WSL); a hold of this system cannot lend late",
            file=sys.stderr,
        )
        return 2
    hits = find_hold(d, ref)
    if len(hits) != 1:
        print(f"heavy_lock lend: {len(hits)} shared holds match {ref}", file=sys.stderr)
        return 2
    f = hits[0]
    with _Mutex(d):
        try:
            info = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            print(f"heavy_lock lend: cannot read {f.name}: {e}", file=sys.stderr)
            return 2
        pid = int(info.get("pid", -1))
        if info.get("system") != system() or not pid_alive(pid):
            print(
                f"heavy_lock lend: {f.name} is not a live hold of this system",
                file=sys.stderr,
            )
            return 2
        if info.get("borrow"):
            print("heavy_lock lend: a hold that borrowed never lends", file=sys.stderr)
            return 2
        late = read_late(d, f)
        if late is None and info.get("lend") is True:
            print(f"heavy_lock lend: pid {pid} already lends (its own meter)")
            return 0
        meter_pid = int((late or {}).get("meter") or -1)
        if late and late.get("lend") is True and _running(meter_pid):
            print(
                f"heavy_lock lend: pid {pid} already lends late "
                f"(since {late.get('since')}, meter pid {meter_pid})"
            )
            return 0
        since = datetime.now(timezone.utc).isoformat(timespec="seconds")
        lend_dir(d).mkdir(parents=True, exist_ok=True)
        _write_json(lend_dir(d) / f.name, {"lend": True, "since": since, "pid": pid})
        info["lend"] = True
        info["lend_late"] = since
        _write_json(f, info)
        if not pid_alive(pid):  # it ended meanwhile: drop what was recreated
            _unlink(f, tries=1)
            _unlink(lend_dir(d) / f.name, tries=1)
            print("heavy_lock lend: the hold ended", file=sys.stderr)
            return 2
        meter = subprocess.Popen(
            _meter_command(d, f.name, every),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
        )
    print(
        f"heavy_lock lend: pid {pid} ({info.get('slots')} slots) lends from "
        f"{since}; meter pid {meter.pid}; nothing is lent before its "
        f"{LEND_WINDOW_S / 60:g} min window is full. Memory is never lent."
    )
    return 0


def lend_off(d: Path, ref: str, timeout: float = 60.0) -> int:
    """Undo ``lend``: the hold lends no more; borrowers already running stay."""
    hits = find_hold(d, ref)
    if len(hits) != 1:
        print(
            f"heavy_lock lend --off: {len(hits)} shared holds match {ref}",
            file=sys.stderr,
        )
        return 2
    f = hits[0]
    with _Mutex(d):
        late = read_late(d, f)
        try:
            info = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            info = None
        if late is None and not (info and "lend_late" in info):
            print(
                f"heavy_lock lend --off: {f.name} was not lent with lend",
                file=sys.stderr,
            )
            return 2
        meter = int((late or {}).get("meter") or -1)
        lend_dir(d).mkdir(parents=True, exist_ok=True)
        off = {"lend": False, "pid": (late or {}).get("pid"), "meter": meter}
        _write_json(lend_dir(d) / f.name, off)
        if info is not None and "lend_late" in info and f.exists():
            info["lend"] = False
            info.pop("lend_late", None)
            _write_json(f, info)
    deadline = time.monotonic() + timeout
    while _running(meter) and time.monotonic() < deadline:
        time.sleep(0.1)
    gone = not _running(meter)
    _unlink(cpu_dir(d) / f.name, tries=5)
    if gone:  # the slot file's "lend": false rules from here
        _unlink(lend_dir(d) / f.name, tries=5)
    print(
        f"heavy_lock lend --off: {f.name} lends no more"
        + ("" if gone else f"; meter pid {meter} still running, its flag kept off")
    )
    return 0 if gone else 1


def late_meter(d: Path, name: str, every: float = METER_EVERY_S) -> int:
    """The detached meter ``lend`` starts: measure the hold's tree and the
    host as ``run``'s heartbeat does, and stop when the hold ends or its flag
    is turned off. Never touches the slot file."""
    me = os.getpid()
    slot, flag = slots_dir(d) / name, lend_dir(d) / name
    try:
        pid = int(json.loads(slot.read_text(encoding="utf-8"))["pid"])
        late = read_late(d, slot)
        if not late or late.get("lend") is not True:
            return 1
        other = int(late.get("meter") or -1)
        if other != me and _running(other):
            return 1  # another meter has it
        late["meter"] = me
        _write_json(flag, late)
        meter = Meter(root=pid)
        meter.sample()
    except (OSError, ValueError, KeyError, TypeError):
        return 1
    try:
        while True:
            time.sleep(every)
            if not slot.exists() or not _running(pid):
                return 0
            late = read_late(d, slot)
            if not late or late.get("lend") is not True or late.get("meter") != me:
                return 0
            meter.sample()
            write_cpu(d, slot, meter.record())
    finally:
        _unlink(cpu_dir(d) / name, tries=5)
        if not slot.exists() or not _running(pid):
            _unlink(flag, tries=5)


SAMPLE_S = 2.0
IDLE_PER_SLOT = 0.05  # cores per booked slot below which a hold is IDLE
# (factor, cores): a hold above factor x slots + cores is CPU OVER (issue #67).
OVER_TOLERANCE = (1.1, 0.5)


def _win_parents() -> dict[int, int]:
    return {pid: v[0] for pid, v in _win_snapshot().items()}


def _win_snapshot() -> dict[int, tuple[int, str]]:
    """{pid: (parent pid, lower-case exe name)} from one Toolhelp snapshot."""
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_void_p),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", ctypes.c_char * 260),
        ]

    k = ctypes.windll.kernel32
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snap = k.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if not snap or snap == ctypes.c_void_p(-1).value:
        return {}
    out: dict[int, tuple[int, str]] = {}
    e = Entry()
    e.dwSize = ctypes.sizeof(Entry)
    try:
        ok = k.Process32First(wintypes.HANDLE(snap), ctypes.byref(e))
        while ok:
            name = e.szExeFile.decode(errors="replace").lower()
            out[int(e.th32ProcessID)] = (int(e.th32ParentProcessID), name)
            ok = k.Process32Next(wintypes.HANDLE(snap), ctypes.byref(e))
    finally:
        k.CloseHandle(wintypes.HANDLE(snap))
    return out


def _win_times(pid: int) -> tuple[int, float] | None:
    """Creation time (raw FILETIME ticks) and CPU seconds from the same handle."""
    import ctypes
    from ctypes import wintypes

    k = ctypes.windll.kernel32
    k.OpenProcess.restype = wintypes.HANDLE
    h = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return None
    times = [wintypes.FILETIME() for _ in range(4)]
    try:
        if not k.GetProcessTimes(wintypes.HANDLE(h), *(ctypes.byref(t) for t in times)):
            return None
    finally:
        k.CloseHandle(wintypes.HANDLE(h))

    def sec(t) -> float:
        return ((t.dwHighDateTime << 32) | t.dwLowDateTime) / 1e7

    born = (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
    return born, sec(times[2]) + sec(times[3])  # kernel + user


def _win_cpu(pid: int) -> float | None:
    times = _win_times(pid)
    return times[1] if times is not None else None


def process_table(
    roots: list[int] | None = None,
) -> dict[int, tuple[int, float]] | None:
    """{pid: (parent pid, CPU seconds)} of this system's processes, or None.

    On Windows the parents come from one snapshot (0.1 s) and CPU is read only
    for the process trees of `roots` when given: psutil's full table took 24 s
    for 549 processes on the shared host (2026-11-14).
    """
    table: dict[int, tuple[int, float]] = {}
    if sys.platform == "win32":
        parents = _win_parents()
        keep: set[int] = set(parents)
        if roots is not None:
            shell = {pid: (ppid, 0.0) for pid, ppid in parents.items()}
            keep = set()
            for root in roots:
                keep |= _tree(shell, root)
        times = {pid: t for pid in keep if (t := _win_times(pid)) is not None}
        for pid, (born, cpu) in times.items():
            ppid = parents[pid]
            # Windows retains an exited parent's PID. If it was reused, cut
            # the stale link but keep the child as a possible hold of its own.
            if ppid in times and born < times[ppid][0]:
                ppid = 0
            table[pid] = (ppid, cpu)
        return table or None
    try:
        import psutil
    except ImportError:
        psutil = None
    if psutil is not None:
        for p in psutil.process_iter(["pid", "ppid", "cpu_times"]):
            t = p.info.get("cpu_times")
            if t is not None:
                table[p.info["pid"]] = (p.info["ppid"] or 0, t.user + t.system)
        return table
    proc = Path("/proc")
    if not proc.is_dir():
        return None
    tick = os.sysconf("SC_CLK_TCK")
    for stat in proc.glob("[0-9]*/stat"):
        try:
            fields = stat.read_text().rsplit(")", 1)[1].split()
            table[int(stat.parent.name)] = (
                int(fields[1]),
                (int(fields[11]) + int(fields[12])) / tick,
            )
        except (OSError, IndexError, ValueError):
            continue
    return table or None


def _tree(table: dict[int, tuple[int, float]], root: int) -> set[int]:
    children: dict[int, list[int]] = {}
    for pid, (ppid, _) in table.items():
        if pid != ppid:
            children.setdefault(ppid, []).append(pid)
    seen: set[int] = set()
    todo = [root]
    while todo:
        pid = todo.pop()
        if pid in seen or pid not in table:
            continue
        seen.add(pid)
        todo.extend(children.get(pid, []))
    return seen


def _pgid(pid: int) -> int | None:
    try:
        return os.getpgid(pid)
    except OSError:
        return None


def _job_tree(table: dict[int, tuple[int, float]], root: int) -> set[int]:
    """``root``'s tree; on POSIX also the members, orphans re-parented to init
    included, of every process group found in it other than ``root``'s own
    (``held_call`` gives the command its own group). A process that starts a
    new session after its parent is gone (``setsid``) is still not followed."""
    tree = _tree(table, root)
    if os.name != "posix" or not tree:
        return tree
    groups = {_pgid(p) for p in tree} - {_pgid(root), None}
    if groups:
        for p in table:
            if p not in tree and _pgid(p) in groups:
                tree |= _tree(table, p)
    return tree


def _win_rss(pid: int) -> int | None:
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    k = ctypes.windll.kernel32
    k.OpenProcess.restype = wintypes.HANDLE
    h = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return None
    c = Counters()
    c.cb = ctypes.sizeof(Counters)
    try:
        if not k.K32GetProcessMemoryInfo(wintypes.HANDLE(h), ctypes.byref(c), c.cb):
            return None
    finally:
        k.CloseHandle(wintypes.HANDLE(h))
    return int(c.WorkingSetSize)


def rss_table(roots: list[int]) -> dict[int, tuple[int, int]]:
    """{pid: (parent pid, resident bytes)} of the trees of `roots` (this system)."""
    out: dict[int, tuple[int, int]] = {}
    if sys.platform == "win32":
        # Use the same creation-time check as the CPU walk.
        for pid, (ppid, _) in (process_table(roots) or {}).items():
            r = _win_rss(pid)
            if r is not None:
                out[pid] = (ppid, r)
        return out
    try:
        import psutil
    except ImportError:
        psutil = None
    if psutil is not None:
        for p in psutil.process_iter(["pid", "ppid", "memory_info"]):
            m = p.info.get("memory_info")
            if m is not None:
                out[p.info["pid"]] = (p.info["ppid"] or 0, int(m.rss))
        return out
    page = os.sysconf("SC_PAGE_SIZE")
    for stat in Path("/proc").glob("[0-9]*/stat"):
        try:
            ppid = int(stat.read_text().rsplit(")", 1)[1].split()[1])
            pages = int((stat.parent / "statm").read_text().split()[1])
            out[int(stat.parent.name)] = (ppid, pages * page)
        except (OSError, IndexError, ValueError):
            continue
    return out


def tree_rss(pids: list[int]) -> dict[int, int | None]:
    """Resident bytes summed over each pid's tree (an upper bound: pages
    shared between processes count once per process). On Windows the members
    of the hold's job count too, whatever became of their parents."""
    table = rss_table(pids)
    shell = {pid: (v[0], 0.0) for pid, v in table.items()}
    out: dict[int, int | None] = {}
    for pid in pids:
        if pid not in table:
            out[pid] = None
            continue
        rss = {q: table[q][1] for q in _job_tree(shell, pid)}
        job = open_job(pid)
        if job is not None:
            for q in (job.pids() or set()) - set(rss):
                rss[q] = _win_rss(q) or 0
            job.close()
        out[pid] = sum(rss.values())
    return out


def tree_cores(pids: list[int], sample_s: float = SAMPLE_S) -> dict[int, float | None]:
    """Cores each pid's process tree used over one sample (None: not
    measurable). A hold with a Job Object is read from its accounting
    (processes that exit during the sample included), others by parents."""
    jobs = {pid: job for pid in pids if (job := open_job(pid)) is not None}
    try:
        start = {pid: (time.monotonic(), job.cpu()) for pid, job in jobs.items()}
        before = process_table(pids)
        if before is None:
            return dict.fromkeys(pids)
        time.sleep(sample_s)
        end = {pid: (time.monotonic(), job.cpu()) for pid, job in jobs.items()}
    finally:
        for job in jobs.values():
            job.close()
    after = process_table(pids) or {}
    out: dict[int, float | None] = {}
    for pid in pids:
        if pid not in after:
            out[pid] = None
            continue
        used = 0.0
        for q in _job_tree(after, pid):
            used += max(0.0, after[q][1] - before.get(q, (0, 0.0))[1])
        out[pid] = used / sample_s
        if pid in jobs:
            (t0, c0), (t1, c1) = start[pid], end[pid]
            if c0 is not None and c1 is not None and t1 > t0:
                out[pid] = (c1 - c0) / (t1 - t0)
    return out


def walk_only(pid: int) -> bool:
    """Windows: the hold has no readable job, so its figures stop at the first
    dead parent (a script Git Bash ran with ``exec``) and are lower bounds."""
    job = open_job(pid)
    if job is not None:
        job.close()
    return sys.platform == "win32" and job is None


# One python3 inside WSL reads every process's stat, the hold marker in its
# environment and its command line (one wsl.exe call, about 0.5 s on glacier).
WSL_PROBE = r"""
import os
tick = os.sysconf("SC_CLK_TCK")
page = os.sysconf("SC_PAGE_SIZE")
for p in os.listdir("/proc"):
    if not p.isdigit():
        continue
    try:
        f = open("/proc/%s/stat" % p).read().rsplit(")", 1)[1].split()
        cpu = (int(f[11]) + int(f[12])) / tick
        mark = "-"
        try:
            for kv in open("/proc/%s/environ" % p, "rb").read().split(b"\0"):
                if kv.startswith(b"RANG_HEAVY_LOCK_PID="):
                    mark = kv.split(b"=", 1)[1].decode()
                    break
        except OSError:
            pass
        cmd = open("/proc/%s/cmdline" % p, "rb").read().replace(b"\0", b" ")
        cmd = " ".join(cmd.decode(errors="replace").split())
        rss = int(open("/proc/%s/statm" % p).read().split()[1]) * page
        print(p, f[1], cpu, rss, mark, cmd, sep="\t")
    except (OSError, IndexError, ValueError):
        pass
"""

WslTable = dict[int, tuple[int, float, str, str, int]]


def parse_wsl_table(text: str) -> WslTable:
    """{pid: (parent pid, CPU seconds, hold marker or "-", command line,
    resident bytes)} from the probe's lines `pid ppid cpu rss mark cmd`."""
    out: WslTable = {}
    for line in text.splitlines():
        parts = line.split("\t", 5)
        if len(parts) < 5:
            continue
        try:
            pid, ppid, cpu = int(parts[0]), int(parts[1]), float(parts[2])
            rss = int(parts[3])
        except ValueError:
            continue
        out[pid] = (ppid, cpu, parts[4], parts[5] if len(parts) > 5 else "", rss)
    return out


def wsl_table(timeout: float = 10.0) -> WslTable | None:
    """WSL's process table seen from Windows, or None (no WSL, or it failed)."""
    if sys.platform != "win32":
        return None
    try:
        p = subprocess.run(
            ["wsl.exe", "-e", "python3", "-c", WSL_PROBE],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    table = parse_wsl_table(p.stdout)
    return table or None


def wsl_tail(command: str) -> str | None:
    """The command a `wsl ... -- cmd` (or `-e`/`--exec`) hold runs inside WSL."""
    tokens = command.split()
    if not tokens or Path(tokens[0].replace("\\", "/")).name.lower() not in (
        "wsl",
        "wsl.exe",
    ):
        return None
    for sep in ("--", "-e", "--exec"):
        if sep in tokens:
            rest = tokens[tokens.index(sep) + 1 :]
            return " ".join(rest) or None
    return None


def wsl_hold_procs(after: WslTable, hold: dict) -> set[int]:
    """A hold's processes inside WSL. A hold registered from WSL is its pid's
    tree; a Windows hold is every WSL process carrying its marker (PID_VAR),
    and the trees of the processes running its `wsl ... --` command (holds
    started before the marker)."""
    shell = {pid: (v[0], v[1]) for pid, v in after.items()}
    pid = int(hold["pid"])
    found: set[int] = set()
    if hold.get("system") == "wsl":
        found = _tree(shell, pid)
    else:
        mark = str(pid)
        roots = [q for q, v in after.items() if v[2] == mark]
        tail = wsl_tail(str(hold.get("command", "")))
        if tail:
            tail = " ".join(tail.split())
            roots += [
                q
                for q, v in after.items()
                if v[3] == tail and after.get(v[0], (0, 0.0, "", ""))[3] != tail
            ]
        for r in roots:
            found |= _tree(shell, r)
    return found


def wsl_hold_cores(
    before: WslTable, after: WslTable, hold: dict, seconds: float
) -> float | None:
    """Cores a hold's processes inside WSL used between two tables, or None
    when none is found (`wsl_hold_procs`)."""
    found = wsl_hold_procs(after, hold)
    if not found or seconds <= 0:
        return None
    # A process started during the sample used all its CPU inside it.
    used = sum(
        max(0.0, after[q][1] - before.get(q, (0, 0.0, "", ""))[1]) for q in found
    )
    return used / seconds


def cpu_over(slots: int, cores: float | None) -> bool:
    """Whether ``cores`` exceeds the booked ``slots`` beyond OVER_TOLERANCE."""
    if cores is None or slots <= 0:
        return False
    return cores > OVER_TOLERANCE[0] * slots + OVER_TOLERANCE[1]


def sustained_over(hold: dict) -> bool:
    """The lend meter's sustained figure (``_cpu`` tree_peak) is CPU OVER."""
    cpu = hold.get("_cpu")
    peak = cpu.get("tree_peak") if isinstance(cpu, dict) else None
    if not isinstance(peak, (int, float)):
        return False
    return cpu_over(int(hold.get("slots") or 0), float(peak))


def use_note(slots: int, cores: float | None) -> str:
    if cores is None:
        return "use n/a"
    idle = " IDLE" if cores < IDLE_PER_SLOT * slots else ""
    over = " CPU OVER" if cpu_over(slots, cores) else ""
    return f"using ~{cores:.1f} cores{idle}{over}"


def mem_note(booked_gb: float, rss_bytes: int | None) -> str:
    """Resident memory of the tree against the booking; OVER when above it."""
    if rss_bytes is None:
        return ""
    gb = rss_bytes / 1e9
    over = " OVER" if booked_gb > 0 and gb > booked_gb else ""
    return f", {gb:.1f}/{booked_gb:g} GB resident{over}"


def lend_note(hold: dict) -> str:
    """The hold's lending state for ``status`` (research/lock-lend.md)."""
    parts: list[str] = []
    late = hold.get("_late")
    if hold.get("borrow"):
        parts.append(f"borrowed {int(hold['borrow'])}")
    elif isinstance(late, dict) and late.get("lend") is True:
        parts.append(f"lends late, since {late.get('since') or '?'}")
    elif not lends(hold):
        parts.append("no-lend")
    cpu = hold.get("_cpu")
    if isinstance(cpu, dict):
        peak = cpu.get("tree_peak")
        covered = float(cpu.get("tree_covered_s") or 0)
        use = lender_use(hold)
        over = " CPU OVER" if sustained_over(hold) else ""
        if cpu.get("blind"):
            if isinstance(peak, (int, float)) and over:
                parts.append(f"sustained ~{peak:.1f} cores{over}")
            parts.append(f"not lending: {cpu['blind']}")
        elif msys_blind(cpu):
            parts.append("not lending: measured by an older copy")
        elif use is not None:
            booked = int(hold.get("slots") or 0)
            tl = cpu.get("tree_lend")
            five = f" (5-min ~{tl:.1f})" if isinstance(tl, (int, float)) else ""
            parts.append(
                f"sustained ~{peak:.1f} cores{five}{over}, lends {booked - use}"
            )
        elif isinstance(peak, (int, float)):
            # Rounded down: "10 of 10 min" once read for a hold short of it.
            parts.append(
                f"sustained ~{peak:.1f} cores{over} over "
                f"{math.floor(covered / 60)} of {LEND_WINDOW_S / 60:g} min"
            )
    return "".join(", " + p for p in parts)


def status(d: Path, sample_s: float = SAMPLE_S) -> None:
    """Holds with booked and real use, then the queue. Reports only."""
    owner = read_owner(d) if d.exists() else None
    shared = live_shared(d, sweep=False)  # reports only: never removes a file
    here = system()
    holds = [j for j in shared if j.get("system") == here]
    if owner and owner.get("system") == here:
        holds.append(owner)
    every = [*shared, *([owner] if owner else [])]
    probe = here == "windows" and bool(every)
    w0 = wsl_table() if probe else None
    t0 = time.monotonic()
    cores = tree_cores([int(j["pid"]) for j in holds], sample_s) if holds else {}
    if not holds and w0 is not None:
        time.sleep(sample_s)
    w1 = wsl_table() if w0 is not None else None
    wsl_s = time.monotonic() - t0
    wsl: dict[int, float | None] = {}
    wsl_rss: dict[int, int] = {}
    if w0 is not None and w1 is not None:
        for j in every:
            wsl[int(j["pid"])] = wsl_hold_cores(w0, w1, j, wsl_s)
            procs = wsl_hold_procs(w1, j)
            if procs:
                wsl_rss[int(j["pid"])] = sum(w1[q][4] for q in procs)
    rss = tree_rss([int(j["pid"]) for j in holds]) if holds else {}

    def booked_gb(j: dict) -> float:
        return CAPACITY_MEM_GB if j is owner else float(j.get("mem") or 0)

    def resident(j: dict) -> int | None:
        mine = rss.get(int(j["pid"])) if j.get("system") == here else None
        inside = wsl_rss.get(int(j["pid"]))
        if mine is None and inside is None:
            return None
        return (mine or 0) + (inside or 0)

    def total(j: dict) -> float | None:
        win = cores.get(int(j["pid"])) if j.get("system") == here else None
        inside = wsl.get(int(j["pid"]))
        if inside is None:
            return win
        return (win or 0.0) + inside

    def note(j: dict, slots: int) -> str:
        c = total(j)
        if j.get("system") != here and c is None:
            return f"use n/a, held from {j.get('system')}"
        extra = " incl. WSL" if wsl.get(int(j["pid"])) is not None else ""
        if j.get("system") == here and walk_only(int(j["pid"])):
            extra += " (parent walk only, may read low)"
        return use_note(slots, c) + extra + mem_note(booked_gb(j), resident(j))

    booked, using = 0, 0.0
    if d.exists():
        line = f"exclusive: {describe(owner)}"
        if owner:
            booked += CAPACITY_SLOTS
            line += f"; {note(owner, CAPACITY_SLOTS)}"
            using += total(owner) or 0.0
        print(line)
    else:
        print("exclusive: free")
    used = sum(int(j.get("slots") or 0) for j in shared)
    used_mem = sum(float(j.get("mem") or 0) for j in shared)
    print(f"shared: {used}/{CAPACITY_SLOTS} slots, {used_mem:g}/{CAPACITY_MEM_GB:g} GB")
    for j in shared:
        slots = int(j.get("slots") or 0)
        booked += slots
        using += total(j) or 0.0
        mark = (", backfilled" if j.get("backfill") else "") + (
            ", filled during a drain" if j.get("fill") else ""
        )
        mark += lend_note(j)
        print(
            f"  {slots} slots {j['mem']:g} GB pid {j['pid']} "
            f"({note(j, slots)}{mark}): {j['command'][:140]}"
        )
    away = sum(1 for j in every if j.get("system") != here and total(j) is None)
    tail = f" ({away} holds of the other system not measured)" if away else ""
    q = queue_dir(d)
    waiting = sorted(q.glob("*.json")) if q.exists() else []
    live = live_tickets(d, sweep=False)
    for i, t in enumerate(waiting, 1):
        try:
            info = json.loads(t.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            info = {}
        if info.get("slots"):
            kind = f"{info['slots']} slots {float(info.get('mem') or 0):g} GB"
        else:
            kind = "exclusive"
        if info.get("priority"):
            kind += f", {info['priority']}"
        waited = waited_s(t)
        kind += f", waited {waited / 60:.0f} min"
        if i == 1 and len(waiting) > 1:
            limit = drain_limit_s(info)
            if is_critical(t):
                kind += "; critical head, no backfill past it"
            elif waited >= limit:
                kind += f"; past its {limit / 60:g} min drain limit, draining"
            else:
                kind += f"; later tickets may backfill until {limit / 60:g} min"
        if any(t == lt for lt, _ in live):
            verdict, why = decide(live, t, shared, d.exists())
            kind += f"; {'may start: ' if verdict else 'waits for '}{why}"
        else:
            kind += "; dead or stale, left for the next waiter to sweep"
        print(f"queue {i}: {t.stem} ({kind})")
    res = {int(j["pid"]): resident(j) for j in every}
    res_gb = sum(r for r in res.values() if r) / 1e9
    over = sum(
        1
        for j in every
        if res[int(j["pid"])] is not None
        and booked_gb(j) > 0
        and res[int(j["pid"])] / 1e9 > booked_gb(j)
    )
    over_note = f", {over} OVER their booking" if over else ""
    slots_of = {
        id(j): CAPACITY_SLOTS if j is owner else int(j.get("slots") or 0) for j in every
    }
    cpu_n = sum(
        1 for j in every if cpu_over(slots_of[id(j)], total(j)) or sustained_over(j)
    )
    if cpu_n:
        over_note += f", {cpu_n} CPU OVER their slots"
    if any("lend" in j or "_cpu" in j for j in shared):
        cap = math.floor(lend_fraction() * CAPACITY_SLOTS)
        base = max([CAPACITY_SLOTS, *(int(j.get("slots") or 0) for j in shared)])
        lent = lending(shared, time.time())
        idle = lent["booked"] - lent["eff"] if lent else 0
        rooms = ""
        if lent:
            # Which gate binds a borrower (2026-12-09): each gate's room.
            r = lend_rooms(lent)
            rooms = (
                f"; a borrower fits up to {max(0, min(r.values()))} slots (cores "
                f"{r['cores']}, host {r['host']}, cap {r['cap']})"
            )
        print(
            f"lending: {idle} booked slots lendable by measurement; overbooked "
            f"{max(0, used - base)} of cap {cap} ({LEND_VAR}){rooms}"
        )
    print(
        f"booked {booked} slots, using ~{using:.1f} cores, "
        f"{res_gb:.1f} GB resident{over_note}{tail}"
    )


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="action", required=True)
    r = sub.add_parser("run", help="run a command holding the lock")
    r.add_argument("--poll", type=float, default=10.0, help="seconds between checks")
    r.add_argument(
        "--slots",
        type=int,
        default=None,
        help=f"run shared on this many of {CAPACITY_SLOTS} threads (default: exclusive)",
    )
    r.add_argument("--mem", type=float, default=4.0, help="GB a shared job may use")
    r.add_argument(
        "--exclusive", action="store_true", help="the whole host (the default)"
    )
    r.add_argument(
        "--priority",
        choices=PRIORITIES,
        default="normal",
        help="critical: served before every normal ticket, never preempting a "
        "running job; only for the release's critical path (E2/E3 acceptance)",
    )
    r.add_argument(
        "--drain",
        type=float,
        default=None,
        metavar="MIN",
        help="minutes later tickets may backfill past this one while it heads "
        "the queue and does not fit; 0 means strict first come, first served "
        f"(default: {DRAIN_VAR}, else {DRAIN_DEFAULT_MIN:g})",
    )
    r.add_argument(
        "--no-lend",
        action="store_true",
        help="a shared job whose idle booked CPU is never lent and which never "
        "borrows: timing runs and jobs whose wall time is a measured result",
    )
    r.add_argument("command", nargs=argparse.REMAINDER)
    st = sub.add_parser(
        "status",
        help="show the holds (booked and real CPU use) and the queue; reports only",
    )
    st.add_argument(
        "--sample", type=float, default=SAMPLE_S, help="seconds of CPU sampling"
    )
    sub.add_parser("break", help="remove the exclusive lock")
    ln = sub.add_parser(
        "lend",
        help="make a running shared hold (pid or slot file) lend its measured idle "
        "CPU from now on, through a detached meter; --off undoes it. Memory is "
        "never lent",
    )
    ln.add_argument("hold", help="the hold's pid or slot file name")
    ln.add_argument("--off", action="store_true", help="stop lending")
    ln.add_argument(
        "--every", type=float, default=METER_EVERY_S, help=argparse.SUPPRESS
    )
    me = sub.add_parser("_meter", help="internal: the detached meter lend starts")
    me.add_argument("hold")
    me.add_argument("--every", type=float, default=METER_EVERY_S)
    me.add_argument("--dir", type=Path, default=None)
    a = p.parse_args(argv)
    d = lock_dir()
    if a.action == "lend":
        return lend_off(d, a.hold) if a.off else lend_on(d, a.hold, a.every)
    if a.action == "_meter":
        return late_meter(a.dir or d, a.hold, a.every)
    if a.action == "status":
        status(d, a.sample)
        return 0
    if a.action == "break":
        if d.exists():
            print(f"removing: {describe(read_owner(d))}")
            release(d)
        return 0
    command = a.command[1:] if a.command[:1] == ["--"] else a.command
    if not command:
        p.error("run needs a command after --")
    slots = None if a.exclusive else a.slots
    drain_s = None if a.drain is None else a.drain * 60.0
    if a.no_lend:
        return run(command, a.poll, slots, a.mem, a.priority, drain_s, no_lend=True)
    return run(command, a.poll, slots, a.mem, a.priority, drain_s)


if __name__ == "__main__":
    sys.exit(main())
