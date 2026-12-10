# SPDX-License-Identifier: MIT
"""Issue #78 measurement: run `rang-core` with every MS read logged.

Usage (as dev_bench's --rang-core, through a shell wrapper):
    READLOG_DIR=<dir> python readlog.py <rang-core arguments>

Writes JSON lines to `<dir>/reads-<pid>.jsonl`:

- `kind: ms`: a read that reached the MS (`core_ms.Table` and
  `core_ms_write.Table`, `getcol` and `_getcol_rows`, cache fills
  included): the calibrate step (`cal_chain._profiled`), table, column,
  first and last row, rows, bytes and seconds from the call to the decoded
  array, and `fill` when the field cache's fill made it;
- `kind: fill`: one `FieldCache._fill` (column, its seconds, of which `put`
  the scratch-file writes);
- `kind: gather`: one read served from the cache (`FieldCache._gather`):
  rows, bytes, seconds;
- `kind: step`: a calibrate step starts.

Rows are mapped to fields with `READLOG_FIELDS`, an .npy of the
MS's FIELD_ID written beforehand by another process (`readsum.py fields`),
so the run opens no extra table and keeps the writer's lock. Counts only: time the stage in runs without this wrapper.
Changes no result; it only wraps the calls. Workers spawned by an executor
are not logged (the runs here have `data.processes` 1).
"""

import json
import os
import sys
import threading
import time

import numpy as np
from rang import cal_chain, core_fieldcache, core_ms, core_ms_write

_DIR = os.environ.get("READLOG_DIR")
_local = threading.local()
_state = {"step": "-", "fill": None}
_out = None
_FIELDS = os.environ.get("READLOG_FIELDS")
_FIELD_ID = None if not _FIELDS else np.load(_FIELDS)


def _write(rec):
    global _out
    if _DIR is None:
        return
    if _out is None:
        os.makedirs(_DIR, exist_ok=True)
        _out = open(os.path.join(_DIR, f"reads-{os.getpid()}.jsonl"), "a")  # noqa: SIM115
    rec["step"] = _state["step"]
    _out.write(json.dumps(rec) + "\n")
    _out.flush()


_orig_decode = core_ms._decode


def _decode(raw, nrows, cell, dtype, nstrings):
    out = _orig_decode(raw, nrows, cell, dtype, nstrings)
    stack = getattr(_local, "stack", None)
    if stack:
        path, name, span, rows, t0 = stack[-1]
        fields = None
        if _FIELD_ID is not None and os.path.basename(str(path)).endswith(".ms"):
            sel = _FIELD_ID[span[0] :] if rows is None else _FIELD_ID[rows]
            fields = [int(f) for f in np.unique(sel)]
        _write(
            {
                "kind": "ms",
                "table": os.path.basename(str(path)),
                "column": name,
                "first": span[0],
                "last": span[1],
                "rows": int(nrows),
                "bytes": int(getattr(out, "nbytes", 0)),
                "seconds": time.perf_counter() - t0,
                "fields": fields,
                "fill": _state["fill"] is not None,
            }
        )
    return out


core_ms._decode = _decode


def _wrap(cls, meth, span_of):
    orig = getattr(cls, meth)

    def wrapper(self, name, *args, **kwargs):
        stack = getattr(_local, "stack", None)
        if stack is None:
            stack = _local.stack = []
        span, rows = span_of(args, kwargs)
        stack.append((self.path, name, span, rows, time.perf_counter()))
        try:
            return orig(self, name, *args, **kwargs)
        finally:
            stack.pop()

    setattr(cls, meth, wrapper)


def _getcol_span(args, kwargs):
    start = int(args[0]) if args else int(kwargs.get("startrow", 0))
    nrow = args[1] if len(args) > 1 else kwargs.get("nrow")
    if nrow is None or int(nrow) <= 0:
        return (start, None), None  # to the end
    return (start, start + int(nrow) - 1), np.arange(start, start + int(nrow))


def _rows_span(args, kwargs):
    rows = np.asarray(args[0] if args else kwargs["rows"], np.int64)
    if not len(rows):
        return (None, None), rows
    return (int(rows.min()), int(rows.max())), rows


for _cls in (core_ms.Table, core_ms_write.Table):
    _wrap(_cls, "getcol", _getcol_span)
    _wrap(_cls, "_getcol_rows", _rows_span)

# The field cache: fills (MS read + scratch write) and gathers (cache reads).
_FC = core_fieldcache.FieldCache
_orig_fill, _orig_put, _orig_gather = _FC._fill, _FC._put, _FC._gather


def _fill(self, source, name, col, field):
    _state["fill"] = {"put": 0.0}
    t0 = time.perf_counter()
    try:
        return _orig_fill(self, source, name, col, field)
    finally:
        put = _state["fill"]["put"]
        _state["fill"] = None
        _write(
            {
                "kind": "fill",
                "column": name,
                "field": int(field),
                "rows": int((self.field_of == field).sum()),
                "bytes": int((self.field_of == field).sum()) * col.row_bytes,
                "seconds": time.perf_counter() - t0,
                "put": put,
            }
        )


def _put(self, col, slots, values):
    t0 = time.perf_counter()
    try:
        return _orig_put(self, col, slots, values)
    finally:
        if _state["fill"] is not None:
            _state["fill"]["put"] += time.perf_counter() - t0


def _gather(self, col, idx, chans):
    t0 = time.perf_counter()
    out = _orig_gather(self, col, idx, chans)
    _write(
        {
            "kind": "gather",
            "column": col.path.stem,
            "rows": len(idx),
            "bytes": int(out.nbytes),
            "seconds": time.perf_counter() - t0,
        }
    )
    return out


_FC._fill, _FC._put, _FC._gather = _fill, _put, _gather

_orig_profiled = cal_chain._profiled


def _profiled(step, say):
    _state["step"] = f"{step.get('type')} {step.get('name')}"
    _write({"kind": "step", "t": time.time()})
    return _orig_profiled(step, say)


cal_chain._profiled = _profiled

if __name__ == "__main__":
    from rang import core_cli

    sys.exit(core_cli.main(sys.argv[1:]))
