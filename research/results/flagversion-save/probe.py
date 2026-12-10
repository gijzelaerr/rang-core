# SPDX-License-Identifier: MIT
"""Issue #467 (from #457's probe): time the parts of a CASA apply's setup
and writes, with no change to rang's code; the flag-version save's parts
(read-back, rename, fsyncs, list) and its process CPU (all threads) too.

    PROBE_OUT=phases.json python probe.py apply <cfg> <ms> --run-dir <dir>

Wraps each function below; a record is (path, wall s, thread CPU s, process
CPU s), where
path is the chain of wrapped calls open on the calling thread (outer/inner),
so inclusive and exclusive times can be summed per part. Table reads and
writes are tagged with the table they touch: `fv` (a flag version) or `ms`.
"""

import atexit
import json
import os
import sys
import threading
import time
from collections import defaultdict

from rang import (
    applycal,
    core_cli,
    core_ms,
    core_ms_write,
    core_pipeline,
    core_writeback,
)
from rang.formats import flagversions

TOT = defaultdict(lambda: [0, 0.0, 0.0, 0.0])  # path -> [calls, wall, cpu, pcpu]
LOCK = threading.Lock()
_local = threading.local()


def _stack():
    s = getattr(_local, "s", None)
    if s is None:
        s = _local.s = []
    return s


def _wrap(owner, name, tag, by_table=False):
    f = getattr(owner, name)

    def g(*a, **k):
        t = tag
        if by_table:
            path = str(getattr(a[0], "path", getattr(a[0], "_path", "")))
            t = f"{tag}[{'fv' if 'flagversions' in path else 'ms'}:{a[1] if len(a) > 1 else ''}]"
        s = _stack()
        s.append(t)
        key = "/".join(s)
        t0, c0, p0 = time.perf_counter(), time.thread_time(), time.process_time()
        try:
            return f(*a, **k)
        finally:
            with LOCK:
                rec = TOT[key]
                rec[0] += 1
                rec[1] += time.perf_counter() - t0
                rec[2] += time.thread_time() - c0
                rec[3] += time.process_time() - p0
            s.pop()

    setattr(owner, name, g)


for owner, name, tag, bt in (
    (core_pipeline, "stage_version", "stage_version", False),
    (core_writeback, "backup_flags", "backup_flags", False),
    (flagversions, "save", "fv.save", False),
    (flagversions, "_create", "fv.create", False),
    (flagversions, "_differs", "fv.differs", False),
    (flagversions, "_digest", "fv.digest", False),
    (flagversions, "_read_back", "fv.read_back", False),
    (flagversions, "_fsync_dir", "fv.fsync_dir", False),
    (flagversions, "_fsync_tree", "fv.fsync_tree", False),
    (flagversions, "_list", "fv.list", False),
    (flagversions.os, "replace", "os.replace", False),
    (flagversions.os, "fsync", "os.fsync", False),
    (flagversions.shutil, "rmtree", "rmtree", False),
    (core_writeback.WriteBack, "begin", "wb.begin", False),
    (core_writeback.WriteBack, "ensure_column", "wb.ensure_column", False),
    (core_writeback.WriteBack, "write", "wb.write", False),
    (core_writeback.WriteBack, "write_flags", "wb.write_flags", False),
    (core_writeback.WriteBack, "close", "wb.close", False),
    (core_writeback, "layout", "layout", False),
    (core_ms_write, "open_table", "msw.open_table", False),
    (core_ms_write.Table, "putcol", "putcol", True),
    (core_ms_write.Table, "getcol", "w.getcol", True),
    (core_ms_write.Table, "addcols", "addcols", False),
    (core_ms_write.Table, "flush", "flush", False),
    (core_ms_write.Table, "close", "w.close", False),
    (core_ms.Table, "getcol", "getcol", True),
    (core_ms, "open_table", "open_table", False),
    (applycal, "_field_angles", "angles", False),
    (applycal, "_read_chunk", "read_chunk", False),
    (applycal, "_compute_chunk", "compute_chunk", False),
    (applycal, "applycal_groups", "applycal_groups", False),
    (core_pipeline, "stage_apply", "stage_apply", False),
):
    if hasattr(owner, name):
        _wrap(owner, name, tag, bt)

T0 = time.perf_counter()


@atexit.register
def _dump():
    out = {k: v for k, v in sorted(TOT.items())}
    with open(os.environ["PROBE_OUT"], "w") as f:
        json.dump({"total": time.perf_counter() - T0, "parts": out}, f, indent=0)


sys.exit(core_cli.main(sys.argv[1:]))
