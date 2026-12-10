# SPDX-License-Identifier: MIT
"""`rang-core` with its MS writes timed (issue #442 measurement).

Wraps, by module attribute, functions main and the branch share:
`core_ms_write.Table.putcol` per column (every MS put through the Python
writer: the flag stage's FLAG, the version saves, apply's columns),
`core_chunks.write_rows` (the flag stage's FLAG writes), `core_flag.flag_rows`
(the kernel) and `flagversions.save`, sums each one's wall seconds
(thread-safe) and appends one JSON line to `$PHASE_OUT` at exit. The
labels nest (a write_rows holds putcols), so they do not sum. Changes no
result and opens no `core_profile`, so the overlapped loops still run.
Used as `--rang-core` of tools/dev_bench.py through a two-line wrapper.
"""

import atexit
import json
import os
import sys
import threading
import time

from rang import core_chunks, core_cli, core_flag, core_ms_write
from rang.formats import flagversions

_lock = threading.Lock()
_seconds = {}
_calls = {}
_started = time.perf_counter()


def _add(label, dt):
    with _lock:
        _seconds[label] = _seconds.get(label, 0.0) + dt
        _calls[label] = _calls.get(label, 0) + 1


def _timed(owner, name, label, by_column=False):
    fn = getattr(owner, name)

    def inner(*args, **kwargs):
        t0 = time.perf_counter()
        try:
            return fn(*args, **kwargs)
        finally:
            lab = label
            if by_column:
                col = kwargs.get("columnname", args[1] if len(args) > 1 else "?")
                lab = f"{label}:{col}"
            _add(lab, time.perf_counter() - t0)

    setattr(owner, name, inner)


_timed(core_chunks, "write_rows", "write_rows")
_timed(core_flag, "flag_rows", "kernel")
_timed(flagversions, "save", "version_save")
_timed(core_ms_write.Table, "putcol", "putcol", by_column=True)


@atexit.register
def _report():
    out = os.environ.get("PHASE_OUT")
    if not out:
        return
    rec = {
        "argv": sys.argv[1:3],
        "wall": round(time.perf_counter() - _started, 2),
        "seconds": {k: round(v, 3) for k, v in sorted(_seconds.items())},
        "calls": dict(sorted(_calls.items())),
    }
    with open(out, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec) + "\n")


if __name__ == "__main__":
    sys.argv[0] = "rang-core"
    sys.exit(core_cli.main())
