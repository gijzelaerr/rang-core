# SPDX-License-Identifier: MIT
"""A calibrate stage's columns read once per field (issue #78,
research/cal-io-fast.md).

Every term of the calibrate chain (K, G, B, F, the polarisation terms, the
A steps) used to read its field's DATA, MODEL_DATA, FLAG, weights and row
metadata again. `active(ms, rows, field_of, columns)` opens a cache of those
columns for the MS rows `rows` (the stage's calibrator rows, `field_of`
giving each row's field) for the duration of a block: the first read of a
column that touches a field reads the whole field's rows of it once, from
the reader that asked (so a `WriteBack` session's lock is kept), into a
scratch file beside the MS; that read and every later read of rows of
cached fields is served from the file. Writes of a cached column through
`core_ms_write.Table.putcol` (FLAG from Asec, extendflags and the solver
flags) are written to the file too, after the MS, so a read returns what
the MS holds. The values are the reader's own, so every result is
unchanged bit for bit.

Issue #79: with `defer` (FLAG and FLAG_ROW in `cal_chain.run`), a
`WriteBack` write of such a column whose rows are all cached goes to the
file only and marks the rows dirty; the dirty rows are written to the MS
once, when the cache closes (the end of the run), or before anything reads
or writes that column of the MS itself (a read of rows the cache does not
hold, a whole column, a write the cache cannot take, a flag backup or
restore). Every read in the process so sees the flags written, and the MS
ends with the same bytes; Asec's applycal and Tricolour, extendflags and
the solver flags no longer write and flush FLAG after each step. Deferral
is for one process only: `cal_chain.run` turns it off when its executor runs
workers.

Issue #454: a read made inside `views()` (the solves' chunk loads, which
only read their columns) of one run of consecutive cached rows, all
channels, of a column that is not deferred, is a read-only view of the
file instead of a copy out of it. The first write of such a column
(`written`, `deferred`) after a view moves the column to a new file, so a
view keeps the values it was read with, as a copy would; a column once
written is copied out on every later read, so it moves at most once. Every
other read is copied as before.

A read with rows outside the cached rows (another field, a whole column)
goes to the MS as before. Only the process that opened the cache uses it
(the executor's workers are spawned and read the MS). The cache is off when
`SNEL_FIELD_CACHE` is `0` or the scratch directory's disk has less free
space than the column's file and a margin (`FREE_MARGIN`).
"""

import atexit
import contextvars
import os
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path

import numpy as np

from . import core_profile

# The free disk space kept beside a column's scratch file (bytes).
FREE_MARGIN = 4 << 30
# The bytes of MS rows read at once while a field is filled (outside the
# solves' chunk budget, so small).
FILL_BLOCK_BYTES = 64 << 20

_ACTIVE = {}  # realpath of the MS -> FieldCache
# Issue #454: True inside `views()`.
_VIEWS = contextvars.ContextVar("snel_fieldcache_views", default=False)


@contextmanager
def views():
    """Inside the block, a read the cache serves may be a read-only view of
    its file (module docstring, issue #454) instead of a copy: for callers
    that do not write into what they read."""
    token = _VIEWS.set(True)
    try:
        yield
    finally:
        _VIEWS.reset(token)


def enabled():
    """False when `SNEL_FIELD_CACHE` is `0` (or `off`, `false`, `no`)."""
    value = os.environ.get("SNEL_FIELD_CACHE", "1").strip().lower()
    return value not in ("0", "off", "false", "no")


def key(path):
    return os.path.realpath(os.fspath(path))


class _Column:
    """One column's scratch file: a cell per cached row, in row order."""

    def __init__(self, path, cell, dtype, nrows):
        self.path = path
        self.cell = tuple(cell)
        self.dtype = np.dtype(dtype)
        self.row_bytes = int(np.prod(self.cell, dtype=np.int64)) * self.dtype.itemsize
        self.nrows = int(nrows)
        self.filled = set()  # fields whose rows the file holds
        self.viewed = False  # issue #454: a view of the file was handed out
        self.written = False  # issue #454: written to; no views of it then
        # Unbuffered, so that a memory map of the file sees every write.
        self.handle = open(path, "w+b", buffering=0)  # noqa: SIM115 - FieldCache.close
        self.handle.truncate(self.row_bytes * self.nrows)

    def put(self, first, values):
        """Write cells `values` (C-contiguous) from slot `first`."""
        view = memoryview(values).cast("B")
        self.handle.seek(first * self.row_bytes)
        while len(view):
            done = self.handle.write(view)
            view = view[done:]

    def mapped(self):
        """The file as a read-only (slot, *cell) array (a memory map: a
        read touches only the pages of the cells and channels it takes)."""
        return np.memmap(self.path, self.dtype, "r", shape=(self.nrows, *self.cell))

    def view(self, first, n):
        """Slots `first` to `first + n` as a read-only array mapped from the
        file (issue #454); the map lives as long as the array."""
        mm = np.memmap(
            self.path,
            self.dtype,
            "r",
            offset=first * self.row_bytes,
            shape=(n, *self.cell),
        )
        self.viewed = True
        return np.asarray(mm)

    def copied(self, path):
        """A new column file at `path` with this file's bytes and fields."""
        new = _Column(path, self.cell, self.dtype, self.nrows)
        new.filled = set(self.filled)
        block = max(1, FILL_BLOCK_BYTES // max(1, self.row_bytes))
        mm = self.mapped()
        for first in range(0, self.nrows, block):
            new.put(first, np.ascontiguousarray(mm[first : first + block]))
        del mm
        return new


class FieldCache:
    """The scratch files of one MS's cached rows (module docstring)."""

    def __init__(self, ms, rows, field_of, columns, directory, defer=()):
        self.ms = Path(ms)
        self.rows = np.asarray(rows, np.int64)
        if len(self.rows) and np.any(np.diff(self.rows) <= 0):
            raise ValueError("rows must be strictly ascending")
        self.field_of = np.asarray(field_of, np.int64)
        if self.field_of.shape != self.rows.shape:
            raise ValueError("one field index per row")
        self.columns = set(columns)
        self.directory = Path(directory)
        self.pid = os.getpid()
        self._cols = {}  # name -> _Column, or None when not cached
        self.defer = frozenset(defer) & self.columns
        self._dirty = {}  # name -> bool per slot: in the file, not in the MS
        self._flushing = False
        self._moves = 0  # issue #454: columns moved to a new file
        self.stats = {"hits": 0, "misses": 0, "fills": 0, "filled_bytes": 0}

    # -- lookups -------------------------------------------------------------
    def _slots(self, rows):
        """Positions of `rows` among the cached rows, or None when one is
        not cached."""
        rows = np.asarray(rows, np.int64)
        if not len(rows) or not len(self.rows):
            return None
        if rows.min() < self.rows[0] or rows.max() > self.rows[-1]:
            return None
        idx = np.searchsorted(self.rows, rows)
        if np.any(self.rows[idx] != rows):
            return None
        return idx

    def get(self, source, name, rows, chans):
        """Column `name` at MS `rows` (any order, as `getcol_rows`), `chans`
        a slice of the channels or None, read through the cache; None when
        the cache does not serve it. `source` is the table asking: its
        `_getcol_rows` reads the MS."""
        if name not in self.columns or os.getpid() != self.pid:
            return None
        # Even a hit can predate this handle's mark. A fill would also
        # read other rows and channels. Let Rust check the exact request.
        if source._pending_shape(name) is not None:
            return None
        idx = self._slots(rows)
        if idx is None:
            self.stats["misses"] += 1
            return None
        col = self._column(source, name)
        if col is None:
            return None
        for f in np.unique(self.field_of[idx]):
            if int(f) not in col.filled:
                self._fill(source, name, col, int(f))
        self.stats["hits"] += 1
        view = _VIEWS.get() and name not in self.defer and not col.written
        return self._gather(col, idx, chans, view)

    def _column(self, source, name):
        if name in self._cols:
            return self._cols[name]
        first = source._getcol_rows(name, self.rows[:1], _raw=True)
        col = None
        if first.dtype.kind in "biufc":  # numbers and flags, not strings
            cell, dtype = first.shape[1:], first.dtype
            need = int(np.prod(cell, dtype=np.int64)) * dtype.itemsize * len(self.rows)
            self.directory.mkdir(parents=True, exist_ok=True)
            if shutil.disk_usage(self.directory).free >= need + FREE_MARGIN:
                col = _Column(
                    self.directory / f"{name}.bin", cell, dtype, len(self.rows)
                )
        self._cols[name] = col
        return col

    @staticmethod
    def _runs(slots):
        """[(position in `slots`, first slot, n)] of runs of consecutive
        slots (`slots` ascending)."""
        if not len(slots):
            return []
        breaks = np.flatnonzero(np.diff(slots) != 1) + 1
        starts = np.concatenate([[0], breaks])
        ends = np.concatenate([breaks, [len(slots)]])
        return [(int(s), int(slots[s]), int(e - s)) for s, e in zip(starts, ends)]

    def _put(self, col, slots, values):
        """Write `values` (one cell per slot, `slots` ascending) to the file."""
        values = np.ascontiguousarray(values, col.dtype)
        for at, first, n in self._runs(slots):
            col.put(first, values[at : at + n])

    def _fill(self, source, name, col, field):
        slots = np.flatnonzero(self.field_of == field)
        block = max(1, FILL_BLOCK_BYTES // max(1, col.row_bytes))
        for b in range(0, len(slots), block):
            part = slots[b : b + block]
            values = source._getcol_rows(name, self.rows[part], _raw=True)
            self._put(col, part, values)
            self.stats["filled_bytes"] += int(values.nbytes)
            del values
        col.filled.add(field)
        self.stats["fills"] += 1
        core_profile.count("cache_fills")

    def _gather(self, col, idx, chans, view=False):
        if view and _whole(chans, col.cell) and np.all(np.diff(idx) == 1):
            # Issue #454: one ascending run of slots, every channel.
            out = col.view(int(idx[0]), len(idx))
            core_profile.count("cache_reads")
            core_profile.count("cache_views")
            core_profile.count("cache_read_bytes", out.nbytes)
            return out
        order = None
        if len(idx) > 1 and np.any(np.diff(idx) <= 0):
            order = np.argsort(idx, kind="stable")
            idx = idx[order]
        mm = col.mapped()
        cut = (slice(None),) if chans is None else (slice(None), chans)
        shape = mm[:1][cut].shape[1:]
        out = np.empty((len(idx), *shape), col.dtype)
        for at, first, n in self._runs(idx):
            out[at : at + n] = mm[first : first + n][cut]
        del mm
        if order is not None:
            back = np.empty_like(out)
            back[order] = out
            out = back
        core_profile.count("cache_reads")
        core_profile.count("cache_read_bytes", out.nbytes)
        return out

    # -- writes --------------------------------------------------------------
    def _unshared(self, name, col):
        """`col`, about to be written, or, when a view of its file was handed
        out, a copy of it in a new file that takes its place (issue #454):
        the views keep the values they were read with."""
        col.written = True
        if not col.viewed:
            return col
        self._moves += 1
        new = col.copied(self.directory / f"{name}.{self._moves}.bin")
        new.written = True
        self._cols[name] = new
        col.handle.close()
        try:
            col.path.unlink()
        except OSError:  # Windows: still mapped by a view; removed at close
            pass
        core_profile.count("cache_moves")
        return new

    def written(self, name, start, values):
        """MS rows `start` onwards of column `name` were written as `values`."""
        col = self._cols.get(name)
        if self._flushing or col is None or not col.filled or os.getpid() != self.pid:
            return
        n = int(values.shape[0])
        lo = np.searchsorted(self.rows, start)
        hi = np.searchsorted(self.rows, start + n)
        if hi <= lo:
            return
        slots = np.arange(lo, hi)
        filled = np.isin(self.field_of[slots], list(col.filled))
        slots = slots[filled]
        if len(slots):
            col = self._unshared(name, col)
            self._put(col, slots, values[self.rows[slots] - start])

    def deferred(self, table, name, start, values):
        """Issue #79: take a write of rows `start` onwards of `name` into
        the file only, if the column is deferred and every row is cached;
        True when taken. Otherwise the column's dirty rows are written to
        the MS first (through `table`) and the caller writes the MS."""
        if name not in self.defer or os.getpid() != self.pid:
            return False
        n = int(values.shape[0])
        lo = int(np.searchsorted(self.rows, start))
        hi = lo + n
        ok = (
            n > 0
            and hi <= len(self.rows)
            and self.rows[lo] == start
            and self.rows[hi - 1] == start + n - 1
        )
        col = self._column(table, name) if ok else None
        if col is None:
            self.flush(name, table)
            return False
        slots = np.arange(lo, hi)
        for f in np.unique(self.field_of[slots]):
            if int(f) not in col.filled:
                self._fill(table, name, col, int(f))
        col = self._unshared(name, col)
        col.put(lo, np.ascontiguousarray(values, col.dtype))
        dirty = self._dirty.get(name)
        if dirty is None:
            dirty = self._dirty[name] = np.zeros(len(self.rows), bool)
        dirty[lo:hi] = True
        core_profile.count("flag_writes_deferred")
        return True

    def prefill(self, source, names, fields):
        """Issue #82: read columns `names` of `fields` into the files now
        (from `source`, as `get` would on first use); True when the cache
        holds every one of them for every row of those fields."""
        fields = [int(f) for f in fields]
        present = {int(f) for f in np.unique(self.field_of)}
        if os.getpid() != self.pid or not set(fields) <= present:
            return False
        for name in names:
            if name not in self.columns or source._pending_shape(name) is not None:
                return False
            col = self._column(source, name)
            if col is None:
                return False
            for f in fields:
                if f not in col.filled:
                    self._fill(source, name, col, f)
        return True

    def flush(self, name=None, table=None):
        """Write the dirty rows of `name` (every deferred column when None)
        to the MS, through `table` when it is a writer, else a writer opened
        for it."""
        names = [n for n in ([name] if name else list(self._dirty)) if n in self._dirty]
        names = [n for n in names if self._dirty[n].any()]
        if not names or self._flushing or os.getpid() != self.pid:
            return
        from . import core_ms_write

        self._flushing = True
        try:
            if hasattr(table, "putcol"):
                self._write_dirty(names, table)
            else:
                with core_ms_write.open_table(self.ms, readonly=False) as t:
                    self._write_dirty(names, t)
        finally:
            self._flushing = False

    def _write_dirty(self, names, writer):
        for name in names:
            col, dirty = self._cols[name], self._dirty[name]
            slots = np.flatnonzero(dirty)
            # runs of consecutive slots of consecutive rows
            rows = self.rows[slots]
            breaks = np.flatnonzero((np.diff(slots) != 1) | (np.diff(rows) != 1)) + 1
            block = max(1, FILL_BLOCK_BYTES // max(1, col.row_bytes))
            mm = col.mapped()
            for part in np.split(slots, breaks):
                for b in range(0, len(part), block):
                    s = part[b : b + block]
                    writer.putcol(
                        name, np.array(mm[s[0] : s[-1] + 1]), int(self.rows[s[0]])
                    )
            del mm
            dirty[:] = False
            core_profile.count("flag_flushes")

    def before_ms(self, name, table=None):
        """The MS's column `name` is about to be read or written directly:
        write its dirty rows first."""
        if name in self._dirty and not self._flushing:
            self.flush(name, table)

    def dropped(self, name):
        """Column `name` was written in a way the cache does not follow:
        forget it (the next read goes to the MS)."""
        col = self._cols.pop(name, None)
        if col is not None:
            col.handle.close()
            try:
                col.path.unlink(missing_ok=True)
            except OSError:  # Windows: still mapped by a view; removed at close
                pass
        self.columns.discard(name)

    def close(self):
        try:
            self.flush()
        finally:
            self._close_files()

    def _close_files(self):
        for col in self._cols.values():
            if col is not None:
                col.handle.close()
        self._cols = {}
        shutil.rmtree(self.directory, ignore_errors=True)
        if self.directory.exists():
            # Windows: a view still maps a file (issue #454); try at exit.
            atexit.register(shutil.rmtree, self.directory, ignore_errors=True)


def _whole(chans, cell):
    """True when `chans` (None or a slice of the first cell axis) keeps
    every channel of a cell of shape `cell`."""
    if chans is None:
        return True
    if not isinstance(chans, slice) or not cell:
        return False
    return chans.indices(int(cell[0])) == (0, int(cell[0]), 1)


def lookup(table, name, rows, chans):
    """The cached values of `table`'s column `name` at `rows`, or None."""
    if not _ACTIVE:
        return None
    cache = _ACTIVE.get(table._cache_key())
    if cache is None:
        return None
    return cache.get(table, name, rows, chans)


def written(table, name, start, values):
    """`table` wrote rows `start` onwards of column `name`."""
    if not _ACTIVE:
        return
    cache = _ACTIVE.get(table._cache_key())
    if cache is not None:
        cache.written(name, int(start), values)


def dropped(table, name):
    if not _ACTIVE:
        return
    cache = _ACTIVE.get(table._cache_key())
    if cache is not None:
        cache.before_ms(name, table)
        cache.dropped(name)


def deferred(table, name, start, values):
    """Issue #79: True when the cache took a write of `table`'s column."""
    if not _ACTIVE:
        return False
    cache = _ACTIVE.get(table._cache_key())
    return cache is not None and cache.deferred(table, name, int(start), values)


def before_ms(table, name):
    """`table` is about to read or write column `name` of the MS itself."""
    if not _ACTIVE:
        return
    cache = _ACTIVE.get(table._cache_key())
    if cache is not None:
        cache.before_ms(name, table)


@contextmanager
def active(ms, rows, field_of, columns, defer=()):
    """Cache `columns` of `ms` at `rows` (ascending; `field_of` each row's
    field index) inside the block, with the writes of the `defer` columns
    held until it ends (issue #79); yields the `FieldCache`, or None when
    the cache is off or another one is open on the MS."""
    k = key(ms)
    if not enabled() or k in _ACTIVE or not len(rows):
        yield None
        return
    directory = tempfile.mkdtemp(prefix=".snel-fields-", dir=Path(k).parent)
    cache = FieldCache(ms, rows, field_of, columns, directory, defer)
    _ACTIVE[k] = cache
    try:
        yield cache
    finally:
        del _ACTIVE[k]
        cache.close()


__all__ = [
    "FREE_MARGIN",
    "FieldCache",
    "active",
    "before_ms",
    "deferred",
    "enabled",
    "lookup",
    "views",
    "written",
]
