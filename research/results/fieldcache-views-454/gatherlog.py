# SPDX-License-Identifier: MIT
"""Issue #454 profile: run `rang-core` with every field cache read logged.

Usage: GATHERLOG_DIR=<dir> python gatherlog.py <rang-core arguments>

Writes JSON lines to `<dir>/gather-<pid>.jsonl`, one per read served from
the cache (`FieldCache._gather`): the calibrate step (`cal_chain._profiled`),
column, rows, runs of consecutive slots, whether the rows came out of order,
the channel cut, bytes, seconds, and the first calling frames outside the
I/O layer; and one `step` record per calibrate step. Counts only: changes no
result, time the stage in runs without it. Workers spawned by an executor
are not logged.
"""

import json
import os
import sys
import time
import traceback

import numpy as np
from rang import cal_chain, core_fieldcache

_DIR = os.environ.get("GATHERLOG_DIR")
_state = {"step": "-"}
_out = None
_SKIP = (
    "core_profile",
    "core_fieldcache",
    "core_ms",
    "core_ms_write",
    "core_chunks",
    "core_writeback",
    "gatherlog",
)


def _write(rec):
    global _out
    if _DIR is None:
        return
    if _out is None:
        os.makedirs(_DIR, exist_ok=True)
        _out = open(os.path.join(_DIR, f"gather-{os.getpid()}.jsonl"), "a")  # noqa: SIM115
    rec["step"] = _state["step"]
    _out.write(json.dumps(rec) + "\n")


def _callers():
    out = []
    for fr in reversed(traceback.extract_stack(limit=14)[:-2]):
        mod = os.path.splitext(os.path.basename(fr.filename))[0]
        if mod in _SKIP:
            continue
        out.append(f"{mod}.{fr.name}:{fr.lineno}")
        if len(out) == 3:
            break
    return out


_FC = core_fieldcache.FieldCache
_orig_gather = _FC._gather


def _gather(self, col, idx, chans, *rest):
    s = np.sort(np.asarray(idx))
    runs = len(self._runs(s))
    reordered = bool(len(idx) > 1 and np.any(np.diff(idx) <= 0))
    t0 = time.perf_counter()
    out = _orig_gather(self, col, idx, chans, *rest)
    sec = time.perf_counter() - t0
    cut = None if chans is None else [chans.start, chans.stop, chans.step]
    _write(
        {
            "kind": "gather",
            "column": col.path.stem,
            "rows": len(idx),
            "runs": runs,
            "reordered": reordered,
            "chans": cut,
            "nchan": int(col.cell[0]) if col.cell else 0,
            "bytes": int(out.nbytes),
            "contiguous": bool(out.flags.c_contiguous),
            "view": not out.flags.writeable,
            "seconds": sec,
            "callers": _callers(),
        }
    )
    return out


_FC._gather = _gather


def _logged(meth, kind):
    orig = getattr(_FC, meth)

    def wrapper(self, name, *args, **kwargs):
        col = self._cols.get(name)
        rec = {
            "kind": kind,
            "column": name,
            "cached": bool(col is not None and col.filled),
        }
        if args:
            values = args[-1]
            rec["rows"] = (
                int(getattr(values, "shape", [0])[0])
                if hasattr(values, "shape")
                else None
            )
        out = orig(self, name, *args, **kwargs)
        if kind == "deferred":
            rec["taken"] = bool(out)
        _write(rec)
        return out

    setattr(_FC, meth, wrapper)


# Writes the cache follows (`written`: MS then file), holds (`deferred`) or
# forgets (`dropped`), per column: which cached columns are ever written.
_logged("written", "written")
_logged("dropped", "dropped")
_orig_deferred = _FC.deferred


def _deferred(self, table, name, start, values):
    out = _orig_deferred(self, table, name, start, values)
    _write(
        {
            "kind": "deferred",
            "column": name,
            "rows": int(values.shape[0]),
            "taken": bool(out),
        }
    )
    return out


_FC.deferred = _deferred

_orig_profiled = cal_chain._profiled


def _profiled(step, say):
    _state["step"] = f"{step.get('type')} {step.get('name')}"
    _write({"kind": "step", "t": time.time()})
    return _orig_profiled(step, say)


cal_chain._profiled = _profiled

if __name__ == "__main__":
    from rang import core_cli

    try:
        rc = core_cli.main(sys.argv[1:])
    finally:
        if _out is not None:
            _out.close()
    sys.exit(rc)
