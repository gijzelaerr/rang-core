# SPDX-License-Identifier: MIT
"""Measurement Set reads at the edge of the Rang core (research/core-e-ms-reader.md).

Opens casacore tables read-only through the core's Rust reader and returns
columns as python-casacore's `getcol` does: one leading row axis, then the
cell axes in reversed casacore order, NumPy dtypes `bool`, `int32`,
`float32`, `float64`, `complex64` and friends, and string columns as object
arrays. Only StandardStMan, IncrementalStMan, TiledShapeStMan,
TiledColumnStMan and TiledCellStMan columns are readable; the description
says which, per column (research/msv2-edge-cases.md). The core
is reached through the extension's `MsTable` (research/core-j-packaging.md;
the C ABI handle path was removed by task P7, research/p7-architecture.md).
"""

import contextlib
import json
import sys
from pathlib import Path

import numpy as np

from . import core, core_fieldcache, core_profile

DTYPES = {
    0: np.dtype("bool"),
    1: np.dtype("int8"),
    2: np.dtype("uint8"),
    3: np.dtype("int16"),
    4: np.dtype("uint16"),
    5: np.dtype("int32"),
    6: np.dtype("uint32"),
    7: np.dtype("float32"),
    8: np.dtype("float64"),
    9: np.dtype("complex64"),
    10: np.dtype("complex128"),
    29: np.dtype("int64"),
}
STRING = 11


def has_reader():
    """True when the extension exposes the Measurement Set reader."""
    return hasattr(core.extension(), "MsTable")


def _decode(raw, nrows, cell, dtype, nstrings):
    """A column's packed bytes (a uint8 array that owns its memory) as
    python-casacore's `getcol` returns them, without a copy."""
    shape = (int(nrows),) + tuple(cell)[::-1]
    if dtype == STRING:
        packed, strings, at = raw.tobytes(), [], 0
        for _ in range(nstrings):
            n = int.from_bytes(packed[at : at + 4], "little")
            strings.append(packed[at + 4 : at + 4 + n].decode("utf-8"))
            at += 4 + n
        return np.asarray(strings, dtype=object).reshape(shape)
    return raw.view(DTYPES[dtype]).reshape(shape)


class Buffers:
    """Output buffers reused across the reads of one table (issue #460).

    A read with `reuse=True` goes into a buffer that no array refers to any
    more, so its pages are already mapped and need no fault on every read
    (most of a tiled read's time once the copies went, #439). Whether a
    buffer is free is its reference count: the arrays a read returns are
    views whose base is the buffer (it owns its memory, so NumPy keeps it as
    their base), and any array, view or memoryview of them that is still
    alive holds it. A buffer is never handed out while anything refers to
    it, whatever the caller keeps. Memory: a free buffer too small for a
    read is dropped, not kept beside the new one, and at most `KEEP`
    (the three blocks the overlapped loops hold, `core_tasks.overlapped`)
    are kept per column; the loops `release` them when they end.
    """

    KEEP = 3
    _EMPTY = np.empty(0, np.uint8)

    def __init__(self):
        self._bufs = {}

    @staticmethod
    def _refs(bufs, i):
        return sys.getrefcount(bufs[i])

    def _free(self, bufs):
        return [i for i in range(len(bufs)) if self._refs(bufs, i) <= _UNHELD]

    def free(self, name):
        """The largest buffer of column `name` that nothing refers to (an
        empty array when there is none)."""
        bufs = self._bufs.get(name, [])
        free = self._free(bufs)
        if not free:
            return self._EMPTY
        return bufs[max(free, key=lambda i: len(bufs[i]))]

    def new(self, name, nbytes):
        """A new buffer of `nbytes` for column `name`, after dropping the
        free ones (all too small: `free` gives the largest); kept for reuse
        when fewer than `KEEP` are kept."""
        bufs = self._bufs.setdefault(name, [])
        for i in sorted(self._free(bufs), reverse=True):
            del bufs[i]
        buf = np.empty(int(nbytes), np.uint8)
        if len(bufs) < self.KEEP:
            bufs.append(buf)
        return buf

    def read(self, read_into, name, *args):
        """`read_into(name, *args, out)` (an extension's `read_into` or
        `read_rows_into`) into a free buffer of column `name`, as `_decode`
        takes it."""
        buf = self.free(name)
        raw, nrows, cell, dtype, nstrings, nbytes = read_into(name, *args, buf)
        if raw is None and nbytes > len(buf):
            del buf  # so that `new` sees it free and drops it
            buf = self.new(name, nbytes)
            raw, nrows, cell, dtype, nstrings, nbytes = read_into(name, *args, buf)
            if raw is None and nbytes > len(buf):
                raise OSError(f"{name}: read needs {nbytes} bytes, buffer {len(buf)}")
        if raw is None:
            raw = buf[:nbytes]
        return raw, nrows, cell, dtype, nstrings

    def clear(self):
        """Drop every buffer (arrays still using one keep it alive)."""
        self._bufs = {}


def release_buffers(source):
    """Drop the reused read buffers (`Buffers`) of a reader, a writer table
    or a `WriteBack` session's table, when a loop that reads with
    `reuse=True` ends; anything else is left alone."""
    table = (
        getattr(source, "table", source) if hasattr(source, "write_flags") else source
    )
    buffers = getattr(table, "_buffers", None)
    if isinstance(buffers, Buffers):
        buffers.clear()


# The reference count of a buffer only `Buffers` holds, as `Buffers._refs`
# sees it (measured, not assumed: it differs between Python versions).
_UNHELD = Buffers._refs([np.empty(1, np.uint8)], 0)


class Table:
    """An open casacore table; use as a context manager or call `close`."""

    # Reads take `reuse=True` (`Buffers`, issue #460).
    REUSE = True

    def __init__(self, path):
        self.path = Path(path)
        rows = _KNOWN_ROWS.get(core_fieldcache.key(self.path)) if _KNOWN_ROWS else None
        if rows is None:
            self._table = core.extension().MsTable(str(self.path))
        else:
            self._table = core.extension().MsTable(str(self.path), rows)
        self.description = json.loads(self._table.describe())
        self.nrows = int(self.description["nrows"])
        self.columns = {c["name"]: c for c in self.description["columns"]}
        self._buffers = Buffers()

    def close(self):
        self._table = None
        self._buffers.clear()

    def _cache_key(self):
        if getattr(self, "_key", None) is None:
            self._key = core_fieldcache.key(self.path)
        return self._key

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def colnames(self):
        return list(self.columns)

    def subtable(self, name):
        return Table(self.path / name)

    @core_profile.timed("read")
    def getcol(self, name, startrow=0, nrow=None, chans=None, reuse=False):
        """Rows `startrow` onwards (all, or `nrow` of them) of one column.
        `chans` (a slice of the first cell axis, the channels of a
        visibility column) reads only those channels: the tiled managers
        read only the tiles they intersect (research/sliced-read.md).
        `reuse` reads into a buffer of this table's that no array refers
        to any more (`Buffers`, issue #460)."""
        if self._table is None:
            raise ValueError("table is closed")
        count = 0 if nrow is None else int(nrow)
        if nrow is not None and count <= 0:
            raise ValueError("nrow must be positive")
        if nrow is not None and core_fieldcache._ACTIVE:  # issue #78
            rows = np.arange(int(startrow), int(startrow) + count, dtype=np.int64)
            hit = core_fieldcache.lookup(self, name, rows, chans)
            if hit is not None:
                return hit
        if core_fieldcache._ACTIVE:  # issue #79: held writes reach the MS first
            core_fieldcache.before_ms(self, name)
        cut = reader_slice(chans)
        if cut is False:
            return self.getcol(name, startrow, nrow)[:, chans]
        if reuse:
            raw, nrows, cell, dtype, nstrings = self._buffers.read(
                self._table.read_into, name, int(startrow), count, cut
            )
        else:
            raw, nrows, cell, dtype, nstrings = self._table.read(
                name, int(startrow), count, cut
            )
        return core_profile.count_read(_decode(raw, nrows, cell, dtype, nstrings))

    @core_profile.timed("read")
    def getcol_rows(self, name, rows, chans=None, reuse=False):
        """The rows `rows` (any order) of one column, in that order, read in
        one call; `chans` and `reuse` as `getcol`."""
        if self._table is None:
            raise ValueError("table is closed")
        if core_fieldcache._ACTIVE:  # issue #78
            hit = core_fieldcache.lookup(self, name, rows, chans)
            if hit is not None:
                return hit
        return self._getcol_rows(name, rows, chans, reuse=reuse)

    def _getcol_rows(self, name, rows, chans=None, _raw=False, reuse=False):
        """`getcol_rows` from the MS itself, not `core_fieldcache` (whose
        held writes, issue #79, are written first unless `_raw`)."""
        if not _raw and core_fieldcache._ACTIVE:
            core_fieldcache.before_ms(self, name)
        cut = reader_slice(chans)
        if cut is False:
            return self._getcol_rows(name, rows, _raw=True)[:, chans]
        rows = np.ascontiguousarray(rows, np.uint64)
        if reuse:
            raw, nrows, cell, dtype, nstrings = self._buffers.read(
                self._table.read_rows_into, name, rows, cut
            )
        else:
            raw, nrows, cell, dtype, nstrings = self._table.read_rows(name, rows, cut)
        return core_profile.count_read(_decode(raw, nrows, cell, dtype, nstrings))


def reader_slice(chans):
    """`chans` (None or a slice of NumPy's first cell axis) as the reader's
    cell slice (the last casacore axis: first pixel and length, -1 to the
    end); None for whole cells, False when the reader cannot take it (a
    step, a negative or empty bound: the caller cuts in NumPy)."""
    if chans is None:
        return None
    if not isinstance(chans, slice) or chans.step not in (None, 1):
        return False
    start = 0 if chans.start is None else int(chans.start)
    if start < 0:
        return False
    if chans.stop is None:
        return [(start, -1)]
    stop = int(chans.stop)
    if stop <= start:
        return False
    return [(start, stop - start)]


def open_table(path):
    return Table(path)


# Issue #82: tables opened with a known row count (realpath -> rows).
_KNOWN_ROWS = {}


@contextlib.contextmanager
def known_rows(path):
    """Inside the block, every `Table` of `path` (the table itself, not its
    subtables) is opened with the row count it has now, so that its
    `table.lock` is not read: a writer in another process (issue #82, the
    calibrate stage's secondary block) rewrites that file's sync record in
    place. The row count must not change meanwhile."""
    k = core_fieldcache.key(path)
    if k in _KNOWN_ROWS:
        yield
        return
    with Table(path) as t:
        rows = t.nrows
    _KNOWN_ROWS[k] = rows
    try:
        yield
    finally:
        del _KNOWN_ROWS[k]
