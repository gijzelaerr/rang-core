# SPDX-License-Identifier: MIT
"""glibc malloc settings for the stages that pay for them (issue #523,
research/results/malloc-523/README.md).

The calibrate chain allocates and frees block-sized NumPy arrays (tens to
hundreds of MB) over and over. With glibc's defaults each one above the
mmap threshold is a fresh `mmap` whose pages fault in on first touch and go
back to the kernel on `free`, and the top of the heap is trimmed as soon as
128 KiB are free: on nash's dev-cal that was 86 M minor faults and 300 s of
system time in a 383 s calibrate. `tune` tells glibc to serve large blocks
from the heap (`M_MMAP_MAX` 0) and never to trim it (`M_TRIM_THRESHOLD`
-1), so that freed pages are reused instead of faulted in again. The
arithmetic is unchanged; the cost is resident memory: freed pages stay
resident, and without more the process keeps its peak heap.

That broke `data.memory_limit_gb` (nash dev-cal at 3 GB: tree peak 2.27 ->
4.02 GB). So `tune` takes the stage's limit and starts a watchdog thread:
every `INTERVAL` seconds it sums the resident sets of the process tree it
belongs to (the stage's process and its children, read from `/proc`), and
when that passes `TARGET_SHARE` of the limit it calls `malloc_trim`, which
gives the free pages of every arena back to the kernel. Below the target the
pages stay for reuse, so the gain holds where the limit leaves room; at the
target the process pays page faults again, as glibc's defaults would. The
tree can pass the target between two samples by what it allocates in
`INTERVAL`; a trim that leaves the tree above the target (live data, not
free pages) backs off for `BACKOFF` seconds.

Linux with glibc only; a no-op elsewhere (Windows and macOS have their own
allocators; musl has no such knobs). The extension's own allocations of 4
MiB and more (`HugePageAlloc`, core/py/src/lib.rs) use `mmap` directly and
are not affected. `RANG_MALLOC=0` (or `off`, `false`, `no`) keeps glibc's
defaults. `stage` sets them for one stage and puts glibc's defaults back
after it (and returns the free heap to the kernel), so that the later
stages of `rang-core run`, one process, run as they would alone; glibc's
dynamic mmap threshold stays fixed at its value then.
"""

import contextlib
import ctypes
import os
import sys
import threading
from pathlib import Path

# mallopt parameters (glibc's malloc.h) and glibc's defaults for them.
M_TRIM_THRESHOLD = -1
M_MMAP_MAX = -4
DEFAULT_TRIM_THRESHOLD = 128 * 1024
DEFAULT_MMAP_MAX = 65536

# The stages measured to gain (research/results/malloc-523/README.md).
STAGES = frozenset({"calibrate"})

# The watchdog: the share of the limit it keeps the tree under, its sampling
# interval and its back-off after a trim that did not help (seconds).
TARGET_SHARE = 0.9
INTERVAL = 0.1
BACKOFF = 2.0

_applied = False
_watch = None  # the running `_Watchdog`, or None


def enabled(env=None):
    """False when `RANG_MALLOC` is `0` (or `off`, `false`, `no`)."""
    value = (os.environ if env is None else env).get("RANG_MALLOC", "1")
    return value.strip().lower() not in ("0", "off", "false", "no")


def _glibc():
    """The C library when it is glibc on Linux, else None."""
    if not sys.platform.startswith("linux"):
        return None
    try:
        libc = ctypes.CDLL(None)
        version = libc.gnu_get_libc_version
        mallopt = libc.mallopt
        trim = libc.malloc_trim
    except (OSError, AttributeError):
        return None
    version.restype = ctypes.c_char_p
    mallopt.argtypes = (ctypes.c_int, ctypes.c_int)
    mallopt.restype = ctypes.c_int
    trim.argtypes = (ctypes.c_size_t,)
    trim.restype = ctypes.c_int
    return libc


def _rss(pid):
    """Resident bytes of `pid` from `/proc`, 0 when it is gone."""
    try:
        text = Path(f"/proc/{pid}/statm").read_text(encoding="ascii")
        return int(text.split()[1]) * os.sysconf("SC_PAGE_SIZE")
    except (OSError, IndexError, ValueError):
        return 0


def _children(pid):
    """The child pids of `pid` (`/proc/<pid>/task/*/children`), [] where
    the kernel does not list them."""
    out = []
    try:
        tasks = list(Path(f"/proc/{pid}/task").iterdir())
    except OSError:
        return out
    for task in tasks:
        try:
            out += [
                int(c) for c in (task / "children").read_text(encoding="ascii").split()
            ]
        except (OSError, ValueError):
            continue
    return out


def tree_rss(root):
    """Resident bytes of `root` and its descendants."""
    total, todo, seen = 0, [root], set()
    while todo:
        pid = todo.pop()
        if pid in seen:
            continue
        seen.add(pid)
        total += _rss(pid)
        todo += _children(pid)
    return total


class _Watchdog(threading.Thread):
    """Trims the heap when the tree of `root` passes `target` bytes."""

    def __init__(self, libc, root, target, interval=None, backoff=None):
        super().__init__(name="rang-malloc-watchdog", daemon=True)
        self.libc, self.root, self.target = libc, root, int(target)
        self.interval = INTERVAL if interval is None else interval
        self.backoff = BACKOFF if backoff is None else backoff
        self.halt = threading.Event()
        self.trims = 0
        self.peak = 0

    def run(self):
        while not self.halt.wait(self.interval):
            rss = tree_rss(self.root)
            self.peak = max(self.peak, rss)
            if rss <= self.target:
                continue
            self.libc.malloc_trim(0)
            self.trims += 1
            if tree_rss(self.root) > self.target:
                self.halt.wait(self.backoff)

    def stop(self):
        self.halt.set()
        self.join()


def applied():
    """True once `tune` has set the options in this process."""
    return _applied


def inherit():
    """What a child process passes to `tune` to follow this one (the same
    limit and tree), or None when the options are not set here."""
    if not _applied:
        return None
    if _watch is None:
        return {}
    return {"limit_bytes": _watch.target / TARGET_SHARE, "root": _watch.root}


def watchdog():
    """The running watchdog (its `trims` and `peak`), or None."""
    return _watch


def tune(stage=None, env=None, limit_bytes=None, root=None):
    """Set the options for `stage` (any stage when None) in this process:
    True when they are set (now or before), False when `stage` is not in
    `STAGES`, `RANG_MALLOC` turns them off, or the C library is not glibc.
    With `limit_bytes`, a watchdog keeps the tree of `root` (this process
    when None) under `TARGET_SHARE` of it."""
    global _applied, _watch
    if stage is not None and stage not in STAGES:
        return False
    if not enabled(env):
        return False
    if _applied:
        return True
    libc = _glibc()
    if libc is None:
        return False
    # mallopt returns 1 on success; -1 for M_TRIM_THRESHOLD is documented as
    # "disables trimming completely" (mallopt(3)).
    ok = libc.mallopt(M_MMAP_MAX, 0) == 1
    ok = libc.mallopt(M_TRIM_THRESHOLD, -1) == 1 and ok
    _applied = ok
    if ok and limit_bytes:
        root = os.getpid() if root is None else int(root)
        _watch = _Watchdog(libc, root, TARGET_SHARE * float(limit_bytes))
        _watch.start()
    return ok


def restore():
    """glibc's defaults back after `tune`, and the free heap returned to
    the kernel (`malloc_trim`); True when they were set."""
    global _applied, _watch
    if not _applied:
        return False
    if _watch is not None:
        _watch.stop()
        _watch = None
    libc = _glibc()
    libc.mallopt(M_MMAP_MAX, DEFAULT_MMAP_MAX)
    libc.mallopt(M_TRIM_THRESHOLD, DEFAULT_TRIM_THRESHOLD)
    libc.malloc_trim(0)
    _applied = False
    return True


@contextlib.contextmanager
def stage(name, env=None, limit_bytes=None):
    """`tune(name)` for the stage's duration, with the watchdog on
    `limit_bytes`, then `restore` (when this stage set them); yields whether
    they are set."""
    before = _applied
    on = tune(name, env, limit_bytes=limit_bytes)
    try:
        yield on
    finally:
        if on and not before:
            restore()
