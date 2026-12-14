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
arithmetic is unchanged; the cost is resident memory: the process keeps its
peak heap until it exits.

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

# mallopt parameters (glibc's malloc.h) and glibc's defaults for them.
M_TRIM_THRESHOLD = -1
M_MMAP_MAX = -4
DEFAULT_TRIM_THRESHOLD = 128 * 1024
DEFAULT_MMAP_MAX = 65536

# The stages measured to gain (research/results/malloc-523/README.md).
STAGES = frozenset({"calibrate"})

_applied = False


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


def applied():
    """True once `tune` has set the options in this process."""
    return _applied


def tune(stage=None, env=None):
    """Set the options for `stage` (any stage when None) in this process:
    True when they are set (now or before), False when `stage` is not in
    `STAGES`, `RANG_MALLOC` turns them off, or the C library is not glibc."""
    global _applied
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
    return ok


def restore():
    """glibc's defaults back after `tune`, and the free heap returned to
    the kernel (`malloc_trim`); True when they were set."""
    global _applied
    if not _applied:
        return False
    libc = _glibc()
    libc.mallopt(M_MMAP_MAX, DEFAULT_MMAP_MAX)
    libc.mallopt(M_TRIM_THRESHOLD, DEFAULT_TRIM_THRESHOLD)
    libc.malloc_trim(0)
    _applied = False
    return True


@contextlib.contextmanager
def stage(name, env=None):
    """`tune(name)` for the stage's duration, then `restore` (when this
    stage set them); yields whether they are set."""
    before = _applied
    on = tune(name, env)
    try:
        yield on
    finally:
        if on and not before:
            restore()
