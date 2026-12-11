# SPDX-License-Identifier: MIT
"""Where a stage step's time goes (issue #312).

`profile()` opens a profile around a piece of work (a calibrate term in
`rang.cal_chain.run`); the functions decorated with `timed(kind)` add their
wall time to every open profile under `kind`:

- `read`: Measurement Set reads (`core_ms.Table`, `core_ms_write.Table`);
- `solve`: the solver and flagger kernels (`rang.cal_delay.solve`,
  `rang.cal_gain`'s kernels, the polarisation kernels,
  `rang.core_flag.flag_rows`);
- `write`: MS writes (`core_writeback.WriteBack`, the flag backup) and
  calibration tables (`rang.formats.caltable.write`).

Only the outermost timed call counts (a read inside a write is write time),
so the three never overlap; `prepare` is the rest of the profile's wall time
(pre-applies, averaging, metadata, Python). `count_read` and `count_write`
add the rows and bytes of each read and write at the lowest level, nested or
not. Work done in another process (`data.processes` above 1) is prepare time
of the parent. Profiling changes no result; with no profile open a decorated
call costs one list test.
"""

import functools
import time
from contextlib import contextmanager

KINDS = ("read", "solve", "write")

_open = []  # the open profiles, innermost last
_inside = [None]  # the kind of the timed call running, or None


class Profile:
    """Seconds by kind and I/O counts of one piece of work."""

    def __init__(self):
        self.started = time.perf_counter()
        self.total = None
        self.seconds = dict.fromkeys(KINDS, 0.0)
        self.io = {
            "reads": 0,
            "rows_read": 0,
            "read_bytes": 0,
            "writes": 0,
            "rows_written": 0,
            "written_bytes": 0,
        }

    def elapsed(self):
        if self.total is not None:
            return self.total
        return time.perf_counter() - self.started

    def record(self):
        """`{"seconds": {total, read, prepare, solve, write}, "io": {...}}`,
        seconds rounded to milliseconds."""
        total = self.elapsed()
        timed = sum(self.seconds.values())
        seconds = {"total": total, **self.seconds, "prepare": max(0.0, total - timed)}
        return {
            "seconds": {k: round(v, 3) for k, v in seconds.items()},
            "io": dict(self.io),
        }


@contextmanager
def profile():
    """A `Profile` of the work inside the block."""
    p = Profile()
    _open.append(p)
    try:
        yield p
    finally:
        p.total = time.perf_counter() - p.started
        _open.remove(p)


def active():
    """Whether a profile is open."""
    return bool(_open)


def timed(kind):
    """Decorator: the call's wall time goes to `kind` of every open profile,
    unless another timed call is running already."""
    if kind not in KINDS:
        raise ValueError(f"kind {kind!r}: one of {KINDS}")

    def wrap(fn):
        @functools.wraps(fn)
        def inner(*args, **kwargs):
            if not _open or _inside[0] is not None:
                return fn(*args, **kwargs)
            _inside[0] = kind
            started = time.perf_counter()
            try:
                return fn(*args, **kwargs)
            finally:
                spent = time.perf_counter() - started
                _inside[0] = None
                for p in _open:
                    p.seconds[kind] += spent

        return inner

    return wrap


def _size(value):
    rows = int(value.shape[0]) if getattr(value, "ndim", 0) else 1
    return rows, int(getattr(value, "nbytes", 0))


def count_read(value):
    """Count one read that returned `value` (an array) in every open profile;
    returns `value`."""
    if _open:
        rows, nbytes = _size(value)
        for p in _open:
            p.io["reads"] += 1
            p.io["rows_read"] += rows
            p.io["read_bytes"] += nbytes
    return value


def count(name, n=1):
    """Add `n` to the I/O count `name` of every open profile (issue #78:
    `cache_fills`, `cache_reads`, `cache_read_bytes`; issue #454:
    `cache_views`, `cache_moves`)."""
    for p in _open:
        p.io[name] = p.io.get(name, 0) + int(n)


def count_write(value):
    """Count one write of `value` (an array) in every open profile."""
    if _open:
        rows, nbytes = _size(value)
        for p in _open:
            p.io["writes"] += 1
            p.io["rows_written"] += rows
            p.io["written_bytes"] += nbytes


__all__ = [
    "KINDS",
    "Profile",
    "active",
    "count",
    "count_read",
    "count_write",
    "profile",
    "timed",
]
