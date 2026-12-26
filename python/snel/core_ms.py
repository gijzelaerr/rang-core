# SPDX-License-Identifier: MIT
"""Measurement Set reads at the edge of the snelkat core (research/core-e-ms-reader.md).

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


def check_fallback(table, name):
    """A missing or unwritten column can still be an interrupted output.

    Only native MS handles carry MAIN keywords. Some callers also accept
    in-memory tables or bound read methods.
    """
    owner = getattr(table, "__self__", table)
    check = getattr(owner, "check_fallback", None)
    if check is not None:
        check(name)


def read_array(ms, read, name, start, count, *, allow_undefined=False):
    """Only a table's assignment metadata can establish that a cell is
    unwritten. A read callback without that probe must propagate errors."""
    try:
        if allow_undefined and count == 1:
            table = getattr(read, "__self__", None)
            defined = getattr(table, "iscelldefined", None)
            if defined is not None and not defined(name, int(start)):
                return None
        return np.asarray(read(name, int(start), int(count)))
    except (OSError, ValueError) as exc:
        raise OSError(f"{ms}: {name} at row {start}: {exc}") from exc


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


class Table:
    """An open casacore table; use as a context manager or call `close`."""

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

    def close(self):
        self._table = None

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

    def check_fallback(self, name):
        self._table.check_fallback(name)

    def _pending_shape(self, name):
        return self._table.pending_shape(name)

    def subtable(self, name):
        return Table(self.path / name)

    def iscelldefined(self, name, row):
        """Whether the storage manager has assigned a cell to this row."""
        if self._table is None:
            raise ValueError("table is closed")
        return self._table.is_defined(name, int(row))

    @core_profile.timed("read")
    def getcol(self, name, startrow=0, nrow=None, chans=None):
        """Rows `startrow` onwards (all, or `nrow` of them) of one column.
        `chans` (a slice of the first cell axis, the channels of a
        visibility column) reads only those channels: the tiled managers
        read only the tiles they intersect (research/sliced-read.md)."""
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
            return _take_channels(
                self,
                name,
                chans,
                count or self.nrows - int(startrow),
                lambda c: self.getcol(name, startrow, nrow, c),
            )
        raw, nrows, cell, dtype, nstrings = self._table.read(
            name, int(startrow), count, cut
        )
        return core_profile.count_read(_decode(raw, nrows, cell, dtype, nstrings))

    @core_profile.timed("read")
    def getcol_rows(self, name, rows, chans=None):
        """The rows `rows` (any order) of one column, in that order, read in
        one call through one tile cache; `chans` as `getcol`."""
        if self._table is None:
            raise ValueError("table is closed")
        if core_fieldcache._ACTIVE:  # issue #78
            hit = core_fieldcache.lookup(self, name, rows, chans)
            if hit is not None:
                return hit
        return self._getcol_rows(name, rows, chans)

    def _getcol_rows(self, name, rows, chans=None, _raw=False):
        """`getcol_rows` from the MS itself, not `core_fieldcache` (whose
        held writes, issue #79, are written first unless `_raw`)."""
        if not _raw and core_fieldcache._ACTIVE:
            core_fieldcache.before_ms(self, name)
        cut = reader_slice(chans)
        if cut is False:
            return _take_channels(
                self,
                name,
                chans,
                len(rows),
                lambda c: self._getcol_rows(name, rows, c, _raw=True),
            )
        rows = np.ascontiguousarray(rows, np.uint64)
        raw, nrows, cell, dtype, nstrings = self._table.read_rows(name, rows, cut)
        return core_profile.count_read(_decode(raw, nrows, cell, dtype, nstrings))


def _take_channels(table, name, chans, nrows, read):
    """NumPy-only cuts must not read pending channels between requested ones."""
    shape = table._pending_shape(name)
    if not shape:
        return read(None)[:, chans]
    if isinstance(chans, slice):
        indices = np.arange(*chans.indices(shape[-1]))
    else:
        indices = np.arange(shape[-1])[chans]
    if not indices.size:
        # Only the result shape and dtype are needed. No cell is requested.
        empty = table._getcol_rows(name, [], _raw=True)
        return empty[:, chans].reshape((nrows, *indices.shape, *empty.shape[2:]))
    parts = [read(slice(int(i), int(i) + 1)) for i in np.ravel(indices)]
    data = np.concatenate(parts, axis=1)
    return data.reshape((len(data), *np.shape(indices), *data.shape[2:]))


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
