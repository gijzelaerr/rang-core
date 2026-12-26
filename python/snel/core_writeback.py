# SPDX-License-Identifier: MIT
"""Write-back to an existing Measurement Set (research/w1-writeback.md, W1).

The interface C4b (CORRECTED_DATA, FLAG, WEIGHT), G6 (MODEL_DATA) and W2
(the general commands) write through::

    from snel import core_writeback as wb

    with wb.WriteBack(ms, stage="applycal") as w:   # backs up FLAG first
        w.ensure_column("CORRECTED_DATA")            # added as CASA adds it
        for start, n in w.chunks():
            data = w.read("DATA", start, n)
            w.write("CORRECTED_DATA", start, data / 2)
            flag = w.read("FLAG", start, n) | new_flags(start, n)
            w.write_flags(start, flag)

`WriteBack` holds the core writer's lock on the MS for the whole session
on Linux only; on Windows and macOS nothing stops a second writer (E5),
and `snel` refuses only a second command on the same run directory.
Before its first write it saves the MS's FLAG and FLAG_ROW as a CASA flag
version (`<ms>.flagversions/flags.<flag_backup>`, default `snel_original`)
unless that version already exists, and it keeps a journal
(`<ms>.flagversions/snel-writeback.json`) that says a session is open. A
session that ends by an exception is marked failed; one that is killed stays
open. Either way, if it may have written FLAG or FLAG_ROW, the next
`WriteBack` on the MS refuses to start (so a half-written FLAG is never
saved as a new original) until the caller chooses
`on_interrupted="restore"` (write the backup back first), `"continue"`
(keep the flags as they are), or calls `restore_flags`; a session that wrote
no flags is not refused, and a column it left half-initialised is
initialised again (E5-22, E5-23). The journal is written only once the MS is
open for writing, and an MS that cannot be written is refused before
anything is saved (E5-24).

A step that rewrites part or all of a data or weight column names it first
(`start_column`) and ends with `finish_column`. Between the two, and after a
step that failed or was killed there, the journal lists the column with the
step's fields and scans as `incomplete`, and `core_ms`, a session and
`snel.gemclean` refuse to read it (`IncompleteColumn`). A later step that
covers those fields and scans, or a new initialisation, clears it.

Every write is flushed before the call returns, so memory follows the chunk
(the tiled writer keeps the tiles it touched until a flush) and a killed
process loses at most the chunk being written. Columns are added as CASA
6.7.6 `clearcal(addmodel=True)` adds them (TiledShapeStMan `TiledModel` and
`TiledCorrected`, about 1 MiB tiles, DATA's comment, DATA's column keywords
on CORRECTED_DATA) and every row is initialised as clearcal leaves it
(CORRECTED_DATA = DATA; MODEL_DATA 1 on the parallel hands, 0 on the cross
hands), but with a fixed cell shape, so an MS whose DATA cells differ in
shape is refused.

Issue #536 (research/weights-keep-536.md): before the first write of WEIGHT,
SIGMA, WEIGHT_SPECTRUM or SIGMA_SPECTRUM, the weight columns the MS had when
the session opened are saved once as weight version `<weight_backup>`
(default `snel_original`, `snel.formats.weightversions`), unless it exists;
a save that fails raises before any weight is written. A session that writes
no weight saves nothing.
"""

import datetime as _dt
import json
import os
import socket
from pathlib import Path

import numpy as np

from . import core_fieldcache, core_ms, core_ms_write, core_profile, legacy
from .formats import _aipsio, flagversions, weightversions

JOURNAL = "snel-writeback.json"
DEFAULT_BACKUP = "snel_original"
# CORR_TYPE codes of the parallel hands (Stokes I, RR, LL, XX, YY).
PARALLEL = frozenset({1, 5, 8, 9, 12})
MANAGER_NAMES = {
    "MODEL_DATA": "TiledModel",
    "CORRECTED_DATA": "TiledCorrected",
    "WEIGHT_SPECTRUM": "TiledWgtSpectrum",
    "SIGMA_SPECTRUM": "TiledSigmaSpectrum",
}
SPECTRUM_COMMENTS = {
    "WEIGHT_SPECTRUM": "Weight for each data point",
    "SIGMA_SPECTRUM": "Estimated rms noise for each data point",
}
DEFAULT_INIT = {
    "MODEL_DATA": "unity",
    "CORRECTED_DATA": "data",
    "CORRECTED_1GC": "data",
    "WEIGHT_SPECTRUM": "weight",
    "SIGMA_SPECTRUM": "sigma",
}
FLAG_COLUMNS = ("FLAG", "FLAG_ROW")
# Chunks of FLAG written by any WriteBack in this process (E5): the pipeline
# compares it before and after a stage to learn whether the stage changed
# the flags that later stages start from.
_flag_puts = 0
TILE_BYTES = 1 << 20
CHUNK_BYTES = 64 << 20
SPECTRUM_SAMPLES = 16


class InterruptedWriteBack(RuntimeError):
    """An earlier write-back session on this MS did not finish."""


class IncompleteColumn(OSError):
    """A step that was writing this column stopped before its end."""


class UnsupportedLayout(ValueError):
    """The MS has a layout write-back does not handle (task W4 owns these)."""


def _spectrum_sample_rows(nrows, ddid=None):
    """Row 0, the first and last row of each `DATA_DESC_ID` (when given), and
    `SPECTRUM_SAMPLES` evenly spread rows across `nrows` (issue #382)."""
    parts = [
        np.array([0, nrows - 1], dtype=np.int64),
        np.linspace(0, nrows - 1, min(nrows, SPECTRUM_SAMPLES)).astype(np.int64),
    ]
    if ddid is not None and len(ddid) == nrows:
        _, first = np.unique(ddid, return_index=True)
        _, last = np.unique(ddid[::-1], return_index=True)
        parts.extend([first, nrows - 1 - last])
    return np.unique(np.concatenate(parts))


def _spectrum_cell_state(ms, read_fn, name, row, cell):
    value = core_ms.read_array(ms, read_fn, name, row, 1, allow_undefined=True)
    if value is None:
        return "absent"
    return "defined" if value.shape[1:] == tuple(cell) else "shape"


def spectrum_populated(ms, table_or_read, name, cell, *, nrows=None):
    """True when `name` (`WEIGHT_SPECTRUM` or `SIGMA_SPECTRUM`) holds `cell`-shaped
    arrays across the sampled rows of `ms`, False when absent or all sampled
    cells are undefined, and raises `UnsupportedLayout` on a partially
    populated column or mismatched cell shape (issues #382, #585; CASA 6.7.6.14
    `applycal` probes)."""
    if hasattr(table_or_read, "colnames"):
        if name not in table_or_read.colnames():
            return False
    elif hasattr(table_or_read, "columns") and name not in table_or_read.columns:
        return False
    if nrows is None:
        n_attr = getattr(table_or_read, "nrows", None)
        nrows = int(n_attr() if callable(n_attr) else n_attr)
    if nrows <= 0:
        return False
    read_fn = (
        table_or_read.getcol if hasattr(table_or_read, "getcol") else table_or_read
    )
    ddid = None
    if nrows <= (1 << 20):
        try:
            ddid = core_ms.read_array(ms, read_fn, "DATA_DESC_ID", 0, nrows)
        except KeyError:
            ddid = None
    rows = _spectrum_sample_rows(nrows, ddid)
    states = {int(r): _spectrum_cell_state(ms, read_fn, name, r, cell) for r in rows}
    found = set(states.values())
    if found == {"defined"}:
        return True
    if found == {"absent"}:
        return False
    by = {k: [r for r, v in states.items() if v == k] for k in sorted(found)}
    text = "; ".join(f"{k} on rows {v[:5]}" for k, v in by.items())
    raise UnsupportedLayout(
        f"{ms}: {name} cells are not all of the DATA shape {tuple(cell)} "
        f"or all unwritten in the rows read ({text}; 'shape' is a cell of "
        "another shape); rewrite the column on every row, or remove it "
        "(issues #382, #585)"
    )


_ROW_OF = {"WEIGHT_SPECTRUM": "WEIGHT", "SIGMA_SPECTRUM": "SIGMA"}


def solve_column(ms, name):
    """The column a solve reads for `name` (issue #592): `name`, or for
    WEIGHT_SPECTRUM and SIGMA_SPECTRUM their per-row column (WEIGHT, SIGMA)
    when the MS lacks the column or none of its sampled cells is defined;
    a partly defined one is refused (`spectrum_populated`, the CASA 6.7.6.14
    rule probed for #585). Other names, and None, are returned as given."""
    if name not in _ROW_OF:
        return name
    with core_ms.open_table(ms) as t:
        if name not in t.colnames():
            return _ROW_OF[name]
        cell = tuple(np.asarray(t.getcol("FLAG", 0, 1)).shape[1:])
        return name if spectrum_populated(ms, t, name, cell) else _ROW_OF[name]


# -- journal ---------------------------------------------------------------------


def journal_path(ms):
    top = flagversions.root(ms)
    return legacy.existing(top / JOURNAL, top / legacy.OLD_JOURNAL)


def read_journal(ms):
    """The journal of the last write-back session on `ms`, or None."""
    path = journal_path(ms)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def _within(a, b, key):
    """Whether `key` ("fields" or "scans") of entry `a` lies within `b`'s."""
    return b.get(key) is None or (a.get(key) is not None and set(a[key]) <= set(b[key]))


def _without(entry, done):
    """`entry` less the rows that `done` selects; None when none are left."""
    if not _within(entry, done, "scans"):
        return entry
    if _within(entry, done, "fields"):
        return None
    if entry.get("fields") is None:
        return entry
    return {
        **entry,
        "fields": [f for f in entry["fields"] if f not in done["fields"]],
    }


def _overlap(a, b):
    """Whether entries `a` and `b` may select the same row."""
    return all(
        a.get(k) is None or b.get(k) is None or set(a[k]) & set(b[k])
        for k in ("fields", "scans")
    )


def _selected(entry, ids):
    """Whether entry `entry` selects one of the rows whose FIELD_ID and
    SCAN_NUMBER `ids(name)` returns."""
    keep = True
    for key, name in (("fields", "FIELD_ID"), ("scans", "SCAN_NUMBER")):
        if entry.get(key) is not None:
            keep = keep & np.isin(ids(name), entry[key])
    return bool(np.any(keep))


def incomplete_columns(journal):
    """{column: [entry]} of the columns `journal` lists as partly written: by
    a step that did not end (`start_column`), or never initialised whole."""
    out = {}
    for entry in (journal or {}).get("incomplete", ()):
        out.setdefault(entry["column"], []).append(entry)
    for name in (journal or {}).get("initialising", ()):
        out.setdefault(name, []).append({"column": name, "stage": journal["stage"]})
    return out


def require_complete(ms, names, selects=None, journal=None):
    """Raise `IncompleteColumn` when a write-back left one of the columns
    `names` of `ms` partly written, or is writing it now. `selects(entry)`:
    whether the rows wanted are among those of a journal entry (default: they
    are)."""
    found = incomplete_columns(journal or read_journal(ms))
    for name in names:
        for entry in found.get(name, ()):
            if selects is not None and not selects(entry):
                continue
            of = "".join(
                f", {what} {entry[k]}"
                for k, what in (("fields", "field ids"), ("scans", "scans"))
                if entry.get(k) is not None
            )
            raise IncompleteColumn(
                f"{ms}: {name} is only partly written: {entry.get('stage') or 'a step'}"
                f"{of} did not finish, or is still running. Run that step again to "
                "its end before anything reads the column. If another program has "
                f"rewritten the whole column since, remove {name} from "
                f"'incomplete' and 'initialising' in {journal_path(ms)}"
            )


def flags_unfinished(journal):
    """True when `journal` is a session that did not finish and may have
    written FLAG or FLAG_ROW, so the MS's flags may be partly written. A
    session that never wrote them left the flags as they were and is not
    refused (E5-22, research/e5-prereview.md). A column is recorded as
    written before its first put, so a kill during that put counts; a
    journal without the record (older than the record) counts too."""
    if not journal or journal.get("state") not in ("open", "failed"):
        return False
    written = journal.get("written")
    if written is None or not journal.get("written_before_put"):
        # Before v0.3.0 a column was recorded after its first put, so a kill
        # during that put left no record: such a journal counts as unfinished.
        return True
    return any(c in written for c in FLAG_COLUMNS)


def _check_writable(ms):
    """Refuse a Measurement Set this process cannot write before anything is
    saved or journalled (E5-24): a read-only file gave a raw "Access is
    denied" after the flag backup and an open journal."""
    for path in (ms, ms / "table.dat", ms / "table.lock"):
        if path.exists() and not os.access(path, os.W_OK):
            raise PermissionError(
                f"{ms} is not writable ({path.name}: permission denied); make it "
                "writable (or work on a copy) and run again. Nothing was written."
            )


def _write_journal(ms, record):
    path = journal_path(ms)
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(record, fh, indent=1, sort_keys=True)
        fh.write("\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
    flagversions._fsync_dir(path.parent)


def _now():
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


# -- layout ----------------------------------------------------------------------


def layout(ms):
    """What write-back needs to know of `ms`: rows, the one DATA cell shape
    (nchan, ncorr), CORR_TYPE, the columns and their descriptions. Raises
    `UnsupportedLayout` when DATA cells differ in shape or correlation
    types between rows."""
    ms = Path(ms)
    with core_ms.open_table(ms) as t:
        nrows = t.nrows
        columns = dict(t.columns)
        if nrows == 0:
            raise UnsupportedLayout(f"{ms} has no rows")
        if "DATA" not in columns:
            raise UnsupportedLayout(f"{ms} has no DATA column")
        ddids = set()
        for start, n in flagversions.spans(nrows, 1 << 20):
            ddids.update(np.unique(t.getcol("DATA_DESC_ID", start, n)).tolist())
        cell = tuple(t.getcol("DATA", 0, 1).shape[1:])
    with core_ms.open_table(ms / "DATA_DESCRIPTION") as dd:
        spw_of = dd.getcol("SPECTRAL_WINDOW_ID")
        pol_of = dd.getcol("POLARIZATION_ID")
    with core_ms.open_table(ms / "SPECTRAL_WINDOW") as sw:
        nchan_of = sw.getcol("NUM_CHAN")
    with core_ms.open_table(ms / "POLARIZATION") as po:
        corr_of = [po.getcol("CORR_TYPE", i, 1)[0] for i in range(po.nrows)]
    shapes, corrs = set(), set()
    for d in sorted(ddids):
        if not 0 <= d < len(spw_of):
            raise UnsupportedLayout(
                f"{ms}: DATA_DESC_ID {d} has no DATA_DESCRIPTION row"
            )
        pol, spw = int(pol_of[d]), int(spw_of[d])
        # A negative id would pick the last row through Python indexing.
        if not 0 <= pol < len(corr_of):
            raise UnsupportedLayout(
                f"{ms}: DATA_DESCRIPTION row {d} names POLARIZATION_ID {pol}, "
                f"but POLARIZATION has {len(corr_of)} rows"
            )
        if not 0 <= spw < len(nchan_of):
            raise UnsupportedLayout(
                f"{ms}: DATA_DESCRIPTION row {d} names SPECTRAL_WINDOW_ID {spw}, "
                f"but SPECTRAL_WINDOW has {len(nchan_of)} rows"
            )
        corr = tuple(int(c) for c in corr_of[pol])
        shapes.add((int(nchan_of[spw]), len(corr)))
        corrs.add(corr)
    if len(shapes) != 1 or len(corrs) != 1:
        raise UnsupportedLayout(
            f"{ms}: DATA cells differ in shape or correlations between data "
            f"descriptions ({sorted(shapes)}, {sorted(corrs)}); write-back needs "
            "one cell shape. Split one spectral window out first, for example with "
            "CASA split or mstransform (spw=...)"
        )
    if shapes != {cell}:
        raise UnsupportedLayout(
            f"{ms}: DATA row 0 has cells {cell}, the subtables say {shapes.pop()}"
        )
    return {
        "nrows": nrows,
        "cell": cell,
        "corr_type": corrs.pop(),
        "columns": columns,
        "descriptions": _aipsio.column_descriptions(ms),
    }


def tile_rows(cell, itemsize):
    """Rows per tile of a tiled column of `cell` (all channels and
    correlations in a tile, about 1 MiB, as CASA's TiledModel)."""
    return max(1, TILE_BYTES // (int(np.prod(cell)) * itemsize))


def chunk_rows_for(cell, chunk_bytes=CHUNK_BYTES, multiple=64):
    """Rows per chunk: about `chunk_bytes` of complex64 cells, a multiple of
    `multiple` rows (tile boundaries of the usual layouts)."""
    rows = chunk_bytes // (int(np.prod(cell)) * 8)
    return max(multiple, rows // multiple * multiple)


def flag_row_all(flag):
    """FLAG_ROW as 'every cell of the row flagged' (helper; C4 decides)."""
    flag = np.asarray(flag, bool)
    return flag.reshape(flag.shape[0], -1).all(axis=1)


# -- the session -----------------------------------------------------------------


class WriteBack:
    """A write-back session on an existing MS; use as a context manager.

    `flag_backup` names the flag version saved before the first write (kept
    if it exists); `weight_backup` the weight version saved before the
    first weight write (kept if it exists; issue #536); `stage` and `comment` are recorded in the journal and the
    version list. `on_interrupted` is "refuse", "restore" or "continue" (see
    the module docstring). `chunk_rows` is the default of `chunks()`.
    `on_chunk(event, column, start, n)` is called with event "backup" after
    each saved chunk of the backup, "written" after each put and before its
    flush, and "flushed" after the flush (tests use it to interrupt)."""

    def __init__(
        self,
        ms,
        flag_backup=DEFAULT_BACKUP,
        stage="",
        comment=None,
        weight_backup=DEFAULT_BACKUP,
        on_interrupted="refuse",
        chunk_rows=None,
        lock_attempts=10,
        lock_wait=1.0,
        on_chunk=None,
    ):
        if on_interrupted not in ("refuse", "restore", "continue"):
            raise ValueError("on_interrupted is 'refuse', 'restore' or 'continue'")
        self.ms = Path(ms)
        self.flag_backup = flag_backup
        self.weight_backup = weight_backup
        self._weight_names = []
        self._weights_kept = False
        self.stage = stage
        self.comment = comment
        self.on_interrupted = on_interrupted
        self._chunk_rows = chunk_rows
        self._lock = (lock_attempts, lock_wait)
        self._on_chunk = on_chunk
        self.table = None
        self.layout = None
        self._journal = None
        self._writing = {}  # {column: its journal entry}, `start_column`
        self._stale = set()  # columns an earlier session left initialising

    # -- lifetime --------------------------------------------------------------
    def begin(self):
        if self.table is not None:
            return self
        if not (self.ms / "table.dat").is_file():
            raise FileNotFoundError(f"{self.ms} is not a casacore table")
        _check_writable(self.ms)
        prior = read_journal(self.ms)
        # A column an earlier session left half-initialised is initialised
        # again, also after a restore (E5-23).
        dirty = list(prior.get("initialising", [])) if prior else []
        incomplete = list(prior.get("incomplete", [])) if prior else []
        if flags_unfinished(prior):
            what = (
                f"an earlier write-back on {self.ms} (stage {prior.get('stage')!r}, "
                f"pid {prior.get('pid')}, started {prior.get('started')}) is "
                f"{prior['state']}"
            )
            if self.on_interrupted == "refuse":
                raise InterruptedWriteBack(
                    f"{what}; FLAG may be partly written. Call "
                    f"snel.core_writeback.restore_flags({str(self.ms)!r}, "
                    f"{prior.get('flag_backup')!r}) to go back to the flags saved "
                    "before it, or pass on_interrupted='restore' or 'continue'."
                )
            if self.on_interrupted == "restore":
                restore_flags(self.ms, prior["flag_backup"])
            if prior.get("flag_backup") and prior["flag_backup"] != self.flag_backup:
                # The earlier session's backup is the last clean state.
                self.flag_backup = prior["flag_backup"]
        self.layout = layout(self.ms)
        # Issue #536: the weight columns as found, saved before the first
        # weight write (`_keep_weights`); a column this session adds is not.
        self._weight_names = [
            c for c in weightversions.COLUMNS if c in self.layout["columns"]
        ]
        self._weights_kept = weightversions.exists(self.ms, self.weight_backup)
        if not flagversions.exists(self.ms, self.flag_backup):
            hook = None
            if self._on_chunk is not None:

                def hook(s, n):
                    self._on_chunk("backup", "FLAG", s, n)

            comment = self.comment or (
                f"snelkat write-back: flags before {self.stage or 'the first write'}"
            )
            flagversions.save(
                self.ms,
                self.flag_backup,
                comment,
                chunk_rows=self.chunk_rows(),
                on_chunk=hook,
            )
        else:
            with core_ms.open_table(
                flagversions.root(self.ms)
                / f"flags.{flagversions.saved_name(self.ms, self.flag_backup)}"
            ) as v:
                if v.nrows != self.layout["nrows"]:
                    raise ValueError(
                        f"flag version {self.flag_backup!r} has {v.nrows} rows, "
                        f"{self.ms} has {self.layout['nrows']}"
                    )
        # The lock first, then the journal, so that a writer refused here
        # leaves no open session behind (E5-22, E5-24).
        try:
            self.table = core_ms_write.open_table(
                self.ms,
                readonly=False,
                lock_attempts=self._lock[0],
                lock_wait=self._lock[1],
            )
        except PermissionError as exc:
            raise PermissionError(
                f"{self.ms} cannot be opened for writing ({exc}); close any program "
                "that holds it, or make it writable, and run again. FLAG was not "
                f"written; flag version {self.flag_backup!r} holds the flags as "
                "they are."
            ) from exc
        self._journal = {
            "state": "open",
            "ms": str(self.ms.resolve()),
            "flag_backup": self.flag_backup,
            "stage": self.stage,
            "pid": os.getpid(),
            "host": socket.gethostname(),
            "started": _now(),
            "initialising": dirty,
            "incomplete": incomplete,
            "written": [],
            "written_before_put": True,
        }
        try:
            _write_journal(self.ms, self._journal)
        except BaseException:
            self.table.close()
            self.table = None
            raise
        self._writing, self._stale = {}, set(dirty)
        return self

    def close(self, error=None):
        if self.table is None:
            return
        try:
            self.table.close()
        finally:
            self.table = None
            self._journal["state"] = "failed" if error is not None else "closed"
            self._journal["finished"] = _now()
            if error is not None:
                self._journal["error"] = f"{type(error).__name__}: {error}"
            _write_journal(self.ms, self._journal)

    def __enter__(self):
        return self.begin()

    def __exit__(self, kind, value, tb):
        self.close(error=value)

    def _require(self):
        if self.table is None:
            raise ValueError("the write-back session is not open")

    def _mark(self, key, name, add=True):
        items = self._journal[key]
        if add and name not in items:
            items.append(name)
        elif not add and name in items:
            items.remove(name)
        else:
            return
        if key == "initialising":
            self._stale.discard(name)
            if not add:  # every row is written now
                self._journal["incomplete"] = [
                    e
                    for e in self._journal["incomplete"]
                    if e["column"] != name or e is self._writing.get(name)
                ]
        _write_journal(self.ms, self._journal)

    def start_column(
        self, name, fields=None, scans=None, in_place=False, resuming=False
    ):
        """Say that a step starts to rewrite column `name` on the rows of
        FIELD_IDs `fields` and scans `scans` (None: all). From its first write
        until `finish_column` those rows count as incomplete and only this
        session reads them. `in_place`: the new values are made from the
        column's old ones, so a column left incomplete there is refused,
        unless the step is `resuming` its own work where it stopped."""
        self._require()

        def ids(values):
            return None if values is None else sorted({int(v) for v in values})

        entry = {
            "column": name,
            "fields": ids(fields),
            "scans": ids(scans),
            "stage": self.stage,
        }
        left = [e for e in self._journal["incomplete"] if e["column"] == name]
        if in_place and (name in self._stale or left):
            require_complete(
                self.ms,
                [name],
                lambda e: (
                    _overlap(e, entry)
                    and not (resuming and e.get("stage") == self.stage)
                ),
                self._journal,
            )
        self._writing[name] = entry

    def finish_column(self, name):
        """The step that `start_column` announced has written all its rows."""
        done = self._writing.pop(name)
        kept = [
            e if e["column"] != name else _without(e, done)
            for e in self._journal["incomplete"]
            if e is not done
        ]
        kept = [e for e in kept if e is not None]
        if kept != self._journal["incomplete"]:
            self._journal["incomplete"] = kept
            _write_journal(self.ms, self._journal)

    def _check_read(self, name, ids):
        if name in self._writing:
            return
        if name in self._stale or any(
            e["column"] == name for e in self._journal["incomplete"]
        ):
            require_complete(
                self.ms, [name], lambda e: _selected(e, ids), self._journal
            )

    def require_complete(self, names, fields=None, scans=None):
        """`require_complete` for the rows of `fields` and `scans` (None:
        all), less the columns this session is writing."""
        want = {"fields": fields, "scans": scans}
        names = [n for n in names if n not in self._writing]
        require_complete(self.ms, names, lambda e: _overlap(e, want), self._journal)

    # -- rows ------------------------------------------------------------------
    @property
    def nrows(self):
        return (
            self.layout["nrows"] if self.layout else core_ms.open_table(self.ms).nrows
        )

    @property
    def cell(self):
        """(nchan, ncorr) of every DATA cell."""
        return self.layout["cell"]

    def chunk_rows(self):
        if self._chunk_rows:
            return int(self._chunk_rows)
        if self.layout is None:
            self.layout = layout(self.ms)
        return chunk_rows_for(self.layout["cell"])

    def chunks(self, chunk_rows=None):
        """[(start, n)] over all rows."""
        if self.layout is None:
            self.layout = layout(self.ms)
        return flagversions.spans(self.layout["nrows"], chunk_rows or self.chunk_rows())

    def colnames(self):
        self._require()
        return self.table.colnames()

    def read(self, name, start, n, chans=None):
        """Rows `start` to `start + n - 1` of a column, read through the
        session's writer (opening the MS with another reader in this
        process would drop the lock); `chans` reads only those channels
        (`core_ms.Table.getcol`)."""
        self._require()
        self._check_read(name, lambda k: self.table.getcol(k, int(start), int(n)))
        return self.table.getcol(name, int(start), int(n), chans=chans)

    def read_rows(self, name, rows, chans=None):
        """The rows `rows` (any order) of a column in one read through the
        session's writer; `chans` as `read`."""
        self._require()
        self._check_read(name, lambda k: self.table.getcol_rows(k, rows))
        return self.table.getcol_rows(name, rows, chans=chans)

    # -- writes ----------------------------------------------------------------
    @core_profile.timed("write")
    def _put(self, name, start, values):
        global _flag_puts
        if name == "DATA":
            # Only FLAG is backed up, so the observed visibilities are never
            # written (E5, research/e5-prereview.md).
            raise ValueError("DATA is never written")
        if name in self._weight_names and not self._weights_kept:
            # A weight column the session added (ensure_column) holds no
            # archive values; its writes do not need the save.
            self.keep_weights()
        n = values.shape[0]
        # Recorded before the put, so that a kill during it is on record
        # (E5-22: only a session that wrote FLAG is refused afterwards).
        entry = self._writing.get(name)
        if entry is not None and not any(
            e is entry for e in self._journal["incomplete"]
        ):
            self._journal["incomplete"].append(entry)
            _write_journal(self.ms, self._journal)
        if name not in self._journal["written"]:
            self._mark("written", name)
        if core_fieldcache._ACTIVE and core_fieldcache.deferred(
            self.table, name, start, values
        ):
            # Issue #79: held by the calibrate run's field cache, written to
            # the MS once (`core_fieldcache`); every read sees it meanwhile.
            if name == "FLAG":
                _flag_puts += 1
            if self._on_chunk is not None:
                self._on_chunk("written", name, int(start), n)
                self._on_chunk("flushed", name, int(start), n)
            return
        self.table.putcol(name, values, int(start))
        if name == "FLAG":
            _flag_puts += 1
        if self._on_chunk is not None:
            self._on_chunk("written", name, int(start), n)
        self.table.flush()
        if self._on_chunk is not None:
            self._on_chunk("flushed", name, int(start), n)

    def keep_weights(self):
        """Save the weight columns as found as weight version
        `weight_backup`, before the first weight write (issues #536, #585).
        A step that also writes other columns calls it before them, so that a
        weight that cannot be read stops it with nothing written."""
        if self._weights_kept:
            return
        active = [
            c
            for c in self._weight_names
            if c not in SPECTRUM_COMMENTS
            or spectrum_populated(
                self.ms,
                self.table,
                c,
                self.layout["cell"],
                nrows=self.layout["nrows"],
            )
        ]
        self._weight_names = active
        if active:
            weightversions.save(
                self.ms,
                self.weight_backup,
                self.table.getcol,
                active,
                self.layout["nrows"],
                chunk_rows=self.chunk_rows(),
            )
            self._journal["weight_backup"] = self.weight_backup
            _write_journal(self.ms, self._journal)
        self._weights_kept = True

    def write(self, name, start, values):
        """Write rows `start` onwards of column `name` (any existing column;
        FLAG and FLAG_ROW go through `write_flags`), then flush."""
        self._require()
        if name in FLAG_COLUMNS:
            if name == "FLAG":
                return self.write_flags(start, values)
            return self.write_flags(start, None, values)
        if name not in self.table.colnames():
            raise ValueError(f"{self.ms} has no column {name}; call ensure_column")
        values = np.asarray(values)
        info = self.layout["columns"].get(name)
        if info is not None and info["is_array"] and values.ndim > 1:
            want = self._cell_of(name)
            if want is not None and values.shape[1:] != want:
                raise ValueError(
                    f"{name}: cells {values.shape[1:]}, the column has {want}"
                )
        if int(start) < 0 or int(start) + values.shape[0] > self.layout["nrows"]:
            raise ValueError(f"{name}: rows {start}+{values.shape[0]} outside the MS")
        self._put(name, start, values)

    def write_flags(self, start, flag, flag_row=None):
        """Write FLAG (rows, nchan, ncorr) and/or FLAG_ROW (rows,) from row
        `start`, exactly as given (merging with the old flags and the
        FLAG_ROW policy are the caller's; see `flag_row_all`)."""
        self._require()
        nrows = self.layout["nrows"]
        if flag is not None:
            flag = np.asarray(flag, bool)
            if flag.shape[1:] != self.layout["cell"]:
                raise ValueError(
                    f"FLAG: cells {flag.shape[1:]}, DATA has {self.layout['cell']}"
                )
            if int(start) < 0 or int(start) + flag.shape[0] > nrows:
                raise ValueError(f"FLAG: rows {start}+{flag.shape[0]} outside the MS")
            self._put("FLAG", start, flag)
        if flag_row is not None:
            flag_row = np.asarray(flag_row, bool).reshape(-1)
            if flag is not None and flag_row.shape[0] != flag.shape[0]:
                raise ValueError("FLAG and FLAG_ROW cover different rows")
            if int(start) < 0 or int(start) + flag_row.shape[0] > nrows:
                raise ValueError(
                    f"FLAG_ROW: rows {start}+{flag_row.shape[0]} outside the MS"
                )
            self._put("FLAG_ROW", start, flag_row)

    # -- columns ---------------------------------------------------------------
    def _cell_of(self, name):
        info = self.layout["columns"].get(name)
        if info is None or not info["is_array"]:
            return None
        if info.get("shape"):
            return tuple(info["shape"])[::-1]
        value = core_ms.read_array(
            self.ms, self.table.getcol, name, 0, 1, allow_undefined=True
        )
        if value is None:
            return self.layout["cell"] if name in SPECTRUM_COMMENTS else None
        return tuple(value.shape[1:])

    def ensure_column(self, name, init="default", tile=None):
        """Make sure column `name` exists with one cell per row of DATA's
        shape and initialise it when it is added (or was being initialised
        by an interrupted session). Data columns are complex64,
        WEIGHT_SPECTRUM and SIGMA_SPECTRUM float32. `init`: "default" (by
        name: MODEL_DATA "unity", CORRECTED_DATA and CORRECTED_1GC "data",
        WEIGHT_SPECTRUM "weight", SIGMA_SPECTRUM "sigma"), "data" (a copy of
        DATA), "unity" (1 on the parallel hands, 0 on the cross hands),
        "zero", "weight"/"sigma" (WEIGHT/SIGMA repeated over channels), a
        callable `(start, n) -> values`, or None (no initial write: the
        caller must write every row). Returns True when the column was
        added. "deferred" (research/selfcal-fastest.md): no initial write,
        and the column stays marked as being initialised until the caller,
        having written every row, calls `initialised(name)`; an interrupted
        session leaves it marked, so the next `ensure_column` initialises it
        again. It returns True when the caller must write every row (the
        column was added, or an interrupted session left it marked)."""
        self._require()
        spectrum = name in SPECTRUM_COMMENTS
        dtype = np.dtype("float32") if spectrum else np.dtype("complex64")
        cell = self.layout["cell"]
        if init == "default":
            init = DEFAULT_INIT.get(name)
            if init is None:
                raise ValueError(f"{name}: give init (no default for this column)")
        added = name not in self.table.colnames()
        if added:
            if name in ("DATA", *FLAG_COLUMNS):
                raise ValueError(f"{name} is not added by write-back")
            data_desc = self.layout["descriptions"].get("DATA", {})
            manager = MANAGER_NAMES.get(name) or "Tiled" + "".join(
                p.capitalize() for p in name.lower().split("_")
            )
            if spectrum:
                comment, keywords = SPECTRUM_COMMENTS[name], {}
            else:
                comment = data_desc.get("comment", "")
                keywords = {} if name == "MODEL_DATA" else data_desc.get("keywords", {})
            rows = tile_rows(cell, dtype.itemsize)
            tile = list(tile) if tile is not None else [cell[1], cell[0], rows]
            desc = core_ms_write.makearrcoldesc(
                name,
                0.0 if spectrum else 0j,
                shape=list(cell),
                valuetype="float" if spectrum else "complex",
                comment=comment,
                datamanagertype="TiledShapeStMan",
                datamanagergroup=manager,
            )
            self._mark("initialising", name)
            self.table.addcols(
                desc,
                {
                    "TYPE": "TiledShapeStMan",
                    "NAME": manager,
                    "SPEC": {"DEFAULTTILESHAPE": tile},
                },
            )
            for key, value in keywords.items():
                self.table.putcolkeyword(name, key, value)
            self.table.flush()
            self.layout["columns"][name] = {
                "name": name,
                "dtype": dtype.name,
                "is_array": True,
                "shape": [cell[1], cell[0]],
            }
        else:
            col_dtype = np.dtype(self.layout["columns"][name]["dtype"])
            if col_dtype != dtype:
                raise UnsupportedLayout(
                    f"{self.ms}: {name} has {col_dtype} cells; "
                    f"write-back needs {dtype} cells {cell}"
                )
            populated = spectrum_populated(
                self.ms, self.table, name, cell, nrows=self.layout["nrows"]
            )
            if not populated:
                if name in self._weight_names:
                    self._weight_names.remove(name)
                self.layout["columns"][name]["shape"] = [cell[1], cell[0]]
                self._mark("initialising", name)
            else:
                have = self.table.getcol(name, 0, 1)
                if have.dtype != dtype or have.shape[1:] != cell:
                    raise UnsupportedLayout(
                        f"{self.ms}: {name} has {have.dtype} cells {have.shape[1:]}; "
                        f"write-back needs {dtype} cells {cell}"
                    )
                if name not in self._journal["initialising"]:
                    return False
        if init == "deferred":
            return True
        if init is not None:
            self._initialise(name, init, dtype)
        self._mark("initialising", name, add=False)
        return added

    def initialised(self, name):
        """End `ensure_column(name, init="deferred")` once every row of
        `name` is written."""
        self._require()
        self._mark("initialising", name, add=False)

    def _initialise(self, name, init, dtype):
        nchan, ncorr = self.layout["cell"]
        parallel = np.array([c in PARALLEL for c in self.layout["corr_type"]])
        for start, n in self.chunks():
            if callable(init):
                values = np.asarray(init(start, n), dtype)
            elif init == "data":
                values = self.read("DATA", start, n).astype(dtype, copy=False)
            elif init == "unity":
                values = np.zeros((n, nchan, ncorr), dtype)
                values[:, :, parallel] = 1
            elif init == "zero":
                values = np.zeros((n, nchan, ncorr), dtype)
            elif init in ("weight", "sigma"):
                per_row = self.read(init.upper(), start, n).astype(dtype, copy=False)
                values = np.repeat(per_row[:, None, :], nchan, axis=1)
            else:
                raise ValueError(f"unknown init {init!r}")
            self._put(name, start, values)


# -- helpers ---------------------------------------------------------------------


def add_imaging_columns(ms, columns=("MODEL_DATA", "CORRECTED_DATA"), **kwargs):
    """Add (and initialise, as clearcal does) MODEL_DATA and CORRECTED_DATA
    where they are missing, in one session. Returns {column: added}."""
    with WriteBack(ms, **kwargs) as w:
        return {c: w.ensure_column(c) for c in columns}


def backup_flags(ms, name=DEFAULT_BACKUP, comment="", chunk_rows=None):
    """Save the MS's FLAG and FLAG_ROW as flag version `name` unless it
    exists. Returns True when it was saved now."""
    if flagversions.exists(ms, name):
        return False
    rows = chunk_rows or chunk_rows_for(layout(ms)["cell"])
    flagversions.save(ms, name, comment, chunk_rows=rows)
    return True


def flag_writes():
    """How many chunks of FLAG this process has written through WriteBack."""
    return _flag_puts


def add_flag_writes(n):
    """Count `n` chunks of FLAG written for this process by a child process
    (issue #82, the calibrate stage's secondary block) or by an MSv4 store's
    write session (`msv4_flags.WriteSession.mark_flag_write`, issue #555)."""
    global _flag_puts
    _flag_puts += int(n)


def restore_weights(ms, name=DEFAULT_BACKUP, chunk_rows=None):
    """Write weight version `name` back into the MS's weight columns
    (issue #536, `snel.formats.weightversions.restore`)."""
    lay = layout(ms)
    rows = chunk_rows or chunk_rows_for(lay["cell"])
    saved = weightversions.columns(ms, name) if weightversions.exists(ms, name) else []
    writes = [
        c
        for c in weightversions.COLUMNS
        if c in lay["columns"] and (c in saved or weightversions.ROW_OF.get(c) in saved)
    ]
    # Until it ends, the columns count as partly written (`start_column`).
    journal = read_journal(ms) or {"stage": "", "state": "closed", "written": []}
    before = journal.get("incomplete", [])
    marks = [{"column": c, "stage": f"the restore of weights {name}"} for c in writes]
    _write_journal(ms, {**journal, "incomplete": before + marks})
    done = weightversions.restore(ms, name, chunk_rows=rows)
    whole = {*done["columns"], *done["spread"]}
    journal["incomplete"] = [
        e for e in before if e["column"] not in whole and e not in marks
    ]
    _write_journal(ms, journal)
    return done


def restore_flags(ms, name=DEFAULT_BACKUP, chunk_rows=None):
    """Write flag version `name` back into FLAG and FLAG_ROW, in chunks,
    and mark an interrupted session's journal as restored. Returns the
    number of rows."""
    rows = chunk_rows or chunk_rows_for(layout(ms)["cell"])
    n = flagversions.restore(ms, name, chunk_rows=rows)
    journal = read_journal(ms)
    if journal and journal.get("state") in ("open", "failed"):
        journal["state"] = "restored"
        journal["restored"] = _now()
        journal["restored_from"] = name
        _write_journal(ms, journal)
    return n


__all__ = [
    "DEFAULT_BACKUP",
    "IncompleteColumn",
    "InterruptedWriteBack",
    "UnsupportedLayout",
    "WriteBack",
    "add_imaging_columns",
    "backup_flags",
    "chunk_rows_for",
    "flag_row_all",
    "flags_unfinished",
    "incomplete_columns",
    "layout",
    "read_journal",
    "require_complete",
    "restore_flags",
    "restore_weights",
    "spectrum_populated",
    "tile_rows",
]
