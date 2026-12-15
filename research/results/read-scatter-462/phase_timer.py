# SPDX-License-Identifier: MIT
"""`rang-core` with the MS read phase timed (issue #439, reader-reuse).

Wraps, by module attribute, the functions main and the branch share:
`core_chunks.read_rows` (the flag stage's block reads), `core_flag.flag_rows`
(the kernel), `core_chunks.write_rows` (FLAG writes) and `flagversions.save`;
sums each one's wall seconds and appends one JSON line to `$PHASE_OUT` at
exit. Changes no result. GeMClean's own read time is its report's
`seconds.read`; apply's reads are `applycal._read_chunk` (on its reader
thread when apply overlaps, #450). After research/results/reader-nozero.
"""

import atexit
import json
import os
import sys
import threading
import time

from rang import applycal, core_chunks, core_cli, core_flag
from rang.formats import flagversions

_lock = threading.Lock()
_seconds = {}
_calls = {}
_started = time.perf_counter()


def _timed(module, name, label):
    fn = getattr(module, name)

    def inner(*args, **kwargs):
        t0 = time.perf_counter()
        try:
            return fn(*args, **kwargs)
        finally:
            dt = time.perf_counter() - t0
            with _lock:
                _seconds[label] = _seconds.get(label, 0.0) + dt
                _calls[label] = _calls.get(label, 0) + 1

    setattr(module, name, inner)


_timed(core_chunks, "read_rows", "read")
_timed(core_flag, "flag_rows", "kernel")
_timed(core_chunks, "write_rows", "write")
_timed(flagversions, "save", "version_save")
_timed(applycal, "_read_chunk", "apply_read")


@atexit.register
def _report():
    out = os.environ.get("PHASE_OUT")
    if not out:
        return
    rec = {
        "argv": sys.argv[1:3],
        "wall": round(time.perf_counter() - _started, 2),
        "seconds": {k: round(v, 2) for k, v in sorted(_seconds.items())},
        "calls": dict(sorted(_calls.items())),
    }
    with open(out, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec) + "\n")


if __name__ == "__main__":
    sys.argv[0] = "rang-core"
    sys.exit(core_cli.main())
