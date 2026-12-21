# SPDX-License-Identifier: MIT
"""CASA flag versions (`<ms>.flagversions/`; research/dfio-formats.md, F6,
and research/w1-writeback.md, W1).

CASA's `flagmanager(mode='save')` writes, next to the Measurement Set,
`<ms>.flagversions/FLAG_VERSION_LIST` (one `name : comment` line per
version) and a table `flags.<name>` with the MS's FLAG (Bool, a
TiledShapeStMan named `TiledFlag`, one hypercube) and FLAG_ROW (Bool,
StandardStMan), the table description named after the version with the
comment `!TablePlot Flag Table : <name>`. `save` writes one through the
core writer; FLAG is written as a fixed-shape column (the writer creates
TiledShapeStMan columns with a fixed shape only), which casacore and CASA
read as they read CASA's own.

A version is written in row chunks (the MS's FLAG is never read whole when
`flag` is not given), under a temporary name; it is read back and compared
with the MS, renamed to `flags.<name>` and only then listed (with fsync), so
a process killed while saving leaves no listed, partial version. `restore`
writes a version back into the MS's FLAG and FLAG_ROW, in row chunks.
`load` reads a version back.
"""

import concurrent.futures
import hashlib
import os
import shutil
from pathlib import Path

import numpy as np

from .. import core, core_fieldcache, core_ms, core_ms_write, core_profile, legacy

LIST = "FLAG_VERSION_LIST"
PARTIAL = ".snel-partial"
# Issue #467: the most reader threads of a save, and the rows its parts are
# a multiple of (a version's tile rows, `_create`).
READ_THREADS = 4
PART_ROWS = 1024


def root(ms):
    """The flag-version directory of `ms` (`<ms>.flagversions`)."""
    return Path(str(ms) + ".flagversions")


def versions(ms):
    """[(name, comment)] of `<ms>.flagversions/FLAG_VERSION_LIST`."""
    path = root(ms) / LIST
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if line.strip():
            name, _, comment = line.partition(" : ")
            out.append((name.strip(), comment))
    return out


def saved_name(ms, name):
    """`name`, or for the original flags the name (`rang_original` before the
    project's rename) they are listed under."""
    names = {n for n, _ in versions(ms)}
    other = legacy.version_alias(name)
    return other if name not in names and other in names else name


def exists(ms, name):
    """True when flag version `name` of `ms` is listed."""
    name = saved_name(ms, name)
    return any(n == name for n, _ in versions(ms))


def _fsync_dir(path):
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _fsync_tree(path):
    """fsync every file of the table at `path` (its tile files, `table.dat`,
    `table.lock`, `table.info`, ...), then its directories (issue #467: a
    version is durable before it is renamed into place and listed)."""
    path = Path(path)
    for p in sorted(path.rglob("*")):
        if p.is_file():
            # Windows' fsync (_commit) needs a handle open for writing.
            with open(p, "rb" if os.name == "posix" else "rb+") as fh:
                os.fsync(fh.fileno())
    for d in sorted((p for p in path.rglob("*") if p.is_dir()), reverse=True):
        _fsync_dir(d)
    _fsync_dir(path)


def _create(path, name, nrow, nchan, ncorr):
    columns = [
        core_ms_write.makearrcoldesc(
            "FLAG",
            False,
            shape=[nchan, ncorr],
            valuetype="boolean",
            datamanagertype="TiledShapeStMan",
            datamanagergroup="TiledFlag",
        ),
        core_ms_write.makescacoldesc("FLAG_ROW", False, valuetype="boolean"),
    ]
    dminfo = {
        "*1": {
            "TYPE": "TiledShapeStMan",
            "NAME": "TiledFlag",
            "SPEC": {"DEFAULTTILESHAPE": [ncorr, nchan, max(1, min(nrow, 1024))]},
            "COLUMNS": ["FLAG"],
        },
        "*2": {
            "TYPE": "StandardStMan",
            "NAME": "StandardStMan",
            "SPEC": {"BUCKETSIZE": 128},
            "COLUMNS": ["FLAG_ROW"],
        },
    }
    descs = [core_ms_write._column_args(c) for c in core_ms_write.maketabdesc(columns)]
    writer = core.extension().ms_create_table(
        str(path),
        (name, "", f"!TablePlot Flag Table : {name}"),
        descs,
        core_ms_write._manager_args(dminfo),
        ("", "", ""),
        int(nrow),
        False,
        False,
    )
    # Issue #467: the version is written under its temporary name, which no
    # reader opens, so its flushes and close do not fsync `table.lock` (each
    # fsync waited on the ext4 journal, up to 5 s on a busy host). `save`
    # fsyncs all its files once, before the rename. The bytes are the same.
    if hasattr(writer, "set_sync"):
        writer.set_sync(False)
    return core_ms_write.Table(path, _writer=writer)


def spans(nrow, chunk_rows):
    """[(start, n)] covering `nrow` rows in chunks of `chunk_rows`."""
    chunk_rows = max(1, int(chunk_rows))
    return [(s, min(chunk_rows, nrow - s)) for s in range(0, nrow, chunk_rows)]


@core_profile.timed("write")
def save(
    ms,
    name,
    comment="",
    flag=None,
    flag_row=None,
    chunk_rows=1024,
    on_chunk=None,
):
    """Save `flag` (row, chan, corr) and `flag_row` (row,) as flag version
    `name` of `ms`; by default the MS's own FLAG and FLAG_ROW, read and
    written `chunk_rows` rows at a time (the MS must not be open for
    writing in this process). `on_chunk(start, n)` is called after each
    chunk is flushed (tests use it to interrupt a save). Returns the
    version's path."""
    ms = Path(ms)
    if exists(ms, name):
        raise ValueError(f"flag version {name!r} exists")
    # Issue #386: on Windows and macOS (case-insensitive file systems by
    # default) flags.<name> and flags.<NAME> are one directory, so a name that
    # differs from a listed one only in case would overwrite that backup.
    # Refused on every platform, so a version list also works on the others.
    for other, _ in versions(ms):
        if other.casefold() == name.casefold():
            raise ValueError(
                f"flag version {name!r} differs from the existing version "
                f"{other!r} only in case; choose another name"
            )
    # A version is the directory flags.<name>: characters that nest it or that
    # Windows refuses in a file name are refused on every platform, so a name
    # saved on Linux also works on Windows.
    if (
        any(c in name for c in '/\\:*?"<>|')
        or " : " in name
        or name.endswith((PARTIAL, legacy.OLD_PARTIAL))
        or not name.strip()
    ):
        raise ValueError(f"flag version name {name!r} is not allowed")
    if (flag is None) != (flag_row is None):
        raise ValueError("give both flag and flag_row, or neither")
    given = flag is not None
    if given:
        flag = np.ascontiguousarray(flag, bool)
        flag_row = np.ascontiguousarray(flag_row, bool)
        nrow, nchan, ncorr = flag.shape
        if flag_row.shape != (nrow,):
            raise ValueError("flag_row must have one value per row")
    else:
        with core_ms.open_table(ms) as t:
            nrow = t.nrows
            if nrow == 0:
                raise ValueError(f"{ms} has no rows")
            _, nchan, ncorr = t.getcol("FLAG", 0, 1).shape
    top = root(ms)
    top.mkdir(exist_ok=True)
    final = top / f"flags.{name}"
    partial = top / f"flags.{name}{PARTIAL}"

    def source(start, n, reader=None):
        if given:
            return flag[start : start + n], flag_row[start : start + n]
        if reader is not None:
            return reader.getcol("FLAG", start, n), reader.getcol("FLAG_ROW", start, n)
        with core_ms.open_table(ms) as t:
            return t.getcol("FLAG", start, n), t.getcol("FLAG_ROW", start, n)

    def same_as_source(start, n, f, r):
        g, q = source(start, n)
        return np.array_equal(f, g) and np.array_equal(r, q)

    if final.exists():
        # A save killed between the rename and the list line (E5-42, WB-10):
        # the version is complete; list it if it holds exactly these flags.
        if partial.exists() or _differs(final, nrow, same_as_source, chunk_rows):
            raise ValueError(f"{final} exists but is not listed; remove it first")
        _list(top, name, comment)
        return final
    shutil.rmtree(partial, ignore_errors=True)

    # Issue #249: the MS's FLAG is read once; the read-back below compares the
    # version with a digest of each part as written. Issue #467: the reads
    # (the MS's chunks and the read-back) and the digests run on up to
    # READ_THREADS threads, each chunk read in row parts, the next chunk read
    # while this one is written. The puts and flushes are the same as before,
    # in order, on this thread. With one thread, or inside a field cache
    # (`core_fieldcache`, issue #79), everything runs here, the MS read
    # through one reader.
    workers = 1 if given or core_fieldcache._ACTIVE else _threads()
    pool = concurrent.futures.ThreadPoolExecutor(workers) if workers > 1 else _Now()
    reader = None

    def read(start, n):
        if reader is not None or given:
            return source(start, n, reader)
        return _read(ms, start, n)  # a reader per part, on its own thread

    def fetch(start, n):
        return [(s, m, pool.submit(read, s, m)) for s, m in _parts(start, n, workers)]

    digests = []  # (start, n, digest) of each part as written
    try:
        t = _create(partial, name, nrow, nchan, ncorr)
        try:
            if not given and workers == 1:
                reader = core_ms.open_table(ms)
            chunks = spans(nrow, chunk_rows)
            ahead = None
            for i, (start, n) in enumerate(chunks):
                if ahead is None:
                    ahead = fetch(start, n)
                parts = [(s, m, x.result()) for s, m, x in ahead]
                for s, m, (f, _) in parts:
                    if f.shape[1:] != (nchan, ncorr):
                        raise ValueError(
                            f"rows {s}-{s + m - 1}: FLAG cells {f.shape[1:]} differ "
                            f"from row 0's {(nchan, ncorr)}; a flag version needs "
                            "one shape"
                        )
                if len(parts) == 1:
                    f, r = parts[0][2]
                else:
                    f = np.concatenate([p[2][0] for p in parts])
                    r = np.concatenate([p[2][1] for p in parts])
                cuts = [(s, m, slice(s - start, s - start + m)) for s, m, _ in parts]
                del parts
                # The next chunk is read while this one is written (threads only:
                # one thread keeps one chunk in memory, as before).
                ahead = None
                if workers > 1 and i + 1 < len(chunks):
                    ahead = fetch(*chunks[i + 1])
                sums = [(s, m, pool.submit(_digest, f[c], r[c])) for s, m, c in cuts]
                t.putcol("FLAG", f, start)
                t.putcol("FLAG_ROW", r, start)
                t.flush()
                digests.extend((s, m, d.result()) for s, m, d in sums)
                del f, r, sums
                if on_chunk is not None:
                    on_chunk(start, n)
        finally:
            if reader is not None:
                reader.close()
            t.close()
        # Read back and compare before the version counts as saved.
        differs = _read_back(partial, nrow, digests, pool)
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
    if differs:
        raise RuntimeError(f"flag version {name}: {differs}")
    # Issue #467: the version's files reach the disk once, here, before the
    # rename (they were never fsynced before; the writer's per-flush fsync of
    # `table.lock` is off, `_create`).
    _fsync_tree(partial)
    os.replace(partial, final)
    _fsync_dir(top)
    _list(top, name, comment)
    return final


def _digest(flag, flag_row):
    """SHA-256 of a chunk's FLAG and FLAG_ROW: shapes and bits (packed
    first, which makes the hash several times faster than over bool bytes)."""
    h = hashlib.sha256()
    for a in (flag, flag_row):
        a = np.asarray(a, bool)
        h.update(repr(a.shape).encode())
        h.update(np.packbits(a, axis=None).data)
    return h.digest()


def _threads():
    """Reader threads of a save: `RAYON_NUM_THREADS` (the host's CPUs
    without it), at most READ_THREADS."""
    try:
        n = int(os.environ.get("RAYON_NUM_THREADS") or 0)
    except ValueError:
        n = 0
    return max(1, min(READ_THREADS, n or os.cpu_count() or 1))


def _parts(start, n, k):
    """[(start, n)] of rows `start` to `start + n - 1` in at most `k` parts,
    each but the last a multiple of PART_ROWS rows."""
    step = -(-n // max(1, k))
    step = -(-step // PART_ROWS) * PART_ROWS
    return [(start + s, m) for s, m in spans(n, step)]


class _Now:
    """An executor that runs each call at once, on the calling thread."""

    def submit(self, fn, *args):
        future = concurrent.futures.Future()
        try:
            future.set_result(fn(*args))
        except BaseException as exc:  # noqa: BLE001 - raised again by result()
            future.set_exception(exc)
        return future

    def shutdown(self, wait=True, cancel_futures=False):
        pass


def _read(path, start, n):
    """FLAG and FLAG_ROW of rows `start` to `start + n - 1` of the table at
    `path`, through a reader of the calling thread's own (a reader is not
    shared between threads)."""
    with core_ms.open_table(path) as t:
        return t.getcol("FLAG", start, n), t.getcol("FLAG_ROW", start, n)


def _read_back(path, nrow, digests, pool):
    """Why the version table at `path` does not hold `nrow` rows whose parts
    have `digests` [(start, n, digest)], or ''; the parts are read and
    digested on `pool`."""
    try:
        v = core_ms.open_table(path)
    except (OSError, ValueError, RuntimeError) as exc:  # not this version
        return f"{path} cannot be read ({exc})"
    with v:
        if v.nrows != nrow:
            return f"{v.nrows} rows, expected {nrow}"

    def same(start, n, digest):
        return _digest(*_read(path, start, n)) == digest

    checks = [(s, m, pool.submit(same, s, m, d)) for s, m, d in digests]
    try:
        for s, m, check in checks:
            if not check.result():
                return (
                    f"rows {s}-{s + m - 1} read back differently from what was written"
                )
    finally:
        for _, _, check in checks:
            check.cancel()
        concurrent.futures.wait([c for _, _, c in checks])
    return ""


def _differs(path, nrow, same, chunk_rows):
    """Why the version table at `path` does not hold the expected rows, or
    ''; `same(start, n, flag, flag_row)` tests each chunk read back."""
    try:
        v = core_ms.open_table(path)
    except (OSError, ValueError, RuntimeError) as exc:  # not this version
        return f"{path} cannot be read ({exc})"
    with v:
        if v.nrows != nrow:
            return f"{v.nrows} rows, expected {nrow}"
        for start, n in spans(nrow, chunk_rows):
            if not same(
                start, n, v.getcol("FLAG", start, n), v.getcol("FLAG_ROW", start, n)
            ):
                return (
                    f"rows {start}-{start + n - 1} read back differently from what "
                    "was written"
                )
    return ""


def _list(top, name, comment):
    """Append `name`'s line to the version list, durably."""
    with (top / LIST).open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(f"{name} : {comment}\n")
        fh.flush()
        os.fsync(fh.fileno())
    _fsync_dir(top)


def load(ms, name, startrow=0, nrow=None):
    """(FLAG, FLAG_ROW) of flag version `name` of `ms`: rows `startrow`
    onwards (all, or `nrow` of them)."""
    path = root(ms) / f"flags.{saved_name(ms, name)}"
    with core_ms.open_table(path) as t:
        return t.getcol("FLAG", startrow, nrow), t.getcol("FLAG_ROW", startrow, nrow)


def restore(ms, name, chunk_rows=1024, table=None, on_chunk=None):
    """Write flag version `name` back into the FLAG and FLAG_ROW of `ms`
    (`flagmanager(mode='restore')`), `chunk_rows` rows at a time, each chunk
    flushed and read back. `table` is an open `core_ms_write.Table` of the
    MS to write through (its lock is kept); without one the MS is opened
    for writing and closed. `on_chunk(start, n)` is called after each
    chunk. Returns the number of rows restored."""
    if not exists(ms, name):
        raise ValueError(f"flag version {name!r} of {ms} does not exist")
    name = saved_name(ms, name)
    with core_ms.open_table(root(ms) / f"flags.{name}") as v:
        nrow = v.nrows
    own = table is None
    t = core_ms_write.open_table(ms, readonly=False) if own else table
    try:
        if t.nrows() != nrow:
            raise ValueError(
                f"flag version {name!r} has {nrow} rows, the MS {t.nrows()}"
            )
        for start, n in spans(nrow, chunk_rows):
            f, r = load(ms, name, start, n)
            t.putcol("FLAG", f, start)
            t.putcol("FLAG_ROW", r, start)
            t.flush()
            if not (
                np.array_equal(t.getcol("FLAG", start, n), f)
                and np.array_equal(t.getcol("FLAG_ROW", start, n), r)
            ):
                raise RuntimeError(
                    f"rows {start}-{start + n - 1} of {ms} read back differently "
                    f"from flag version {name!r}"
                )
            if on_chunk is not None:
                on_chunk(start, n)
    finally:
        if own:
            t.close()
    return nrow


def delete(ms, name):
    """Remove flag version `name` of `ms` (`flagmanager(mode='delete')`):
    its line from the list first (rewritten to a temporary file, fsynced,
    then renamed over it), then its directory, so a killed delete leaves at
    worst an unlisted directory, which `save` reports. Returns its path."""
    if not exists(ms, name):
        raise ValueError(f"flag version {name!r} of {ms} does not exist")
    name = saved_name(ms, name)
    top = root(ms)
    keep = [(n, c) for n, c in versions(ms) if n != name]
    tmp = top / f"{LIST}{PARTIAL}"
    with tmp.open("w", encoding="utf-8", newline="\n") as fh:
        fh.writelines(f"{n} : {c}\n" for n, c in keep)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, top / LIST)
    _fsync_dir(top)
    path = top / f"flags.{name}"
    shutil.rmtree(path, ignore_errors=True)
    return path


__all__ = [
    "delete",
    "exists",
    "load",
    "restore",
    "root",
    "save",
    "saved_name",
    "spans",
    "versions",
]
