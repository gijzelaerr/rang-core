# SPDX-License-Identifier: MIT
"""Issue #469, measure first: time the parts of a CASA apply with calwt on,
with no change to rang's code (main's or the branch's).

    PROBE_OUT=phases.json python probe.py apply <cfg> <ms> --run-dir <dir>

Wraps each function below; a record is (path, calls, wall s, thread CPU s),
where path is the chain of wrapped calls open on the calling thread
(outer/inner). Table reads are tagged with their column. `_correct` also
counts its (field, data description) groups and how many of them hold
every row of their chunk (where `slice(None)` replaces the fancy index).
The overlapped loop stays on (a `core_profile` would make it serial).
"""

import atexit
import json
import os
import sys
import threading
import time
from collections import defaultdict

import numpy as np
from rang import applycal, cal_apply, core_cli, core_ms, core_ms_write, core_writeback

TOT = defaultdict(lambda: [0, 0.0, 0.0])  # path -> [calls, wall, cpu]
GROUPS = {"chunks": 0, "groups": 0, "whole": 0, "rows": 0}
_local = threading.local()


def _stack():
    s = getattr(_local, "s", None)
    if s is None:
        s = _local.s = []
    return s


def _wrap(owner, name, tag, by_column=False):
    f = getattr(owner, name)

    def g(*a, **k):
        t = f"{tag}[{a[1]}]" if by_column and len(a) > 1 else tag
        s = _stack()
        s.append(t)
        key = "/".join(s)
        t0, c0 = time.perf_counter(), time.thread_time()
        try:
            return f(*a, **k)
        finally:
            rec = TOT[key]
            rec[0] += 1
            rec[1] += time.perf_counter() - t0
            rec[2] += time.thread_time() - c0
            s.pop()

    setattr(owner, name, g)


_correct = applycal._correct


def _count(ctx, c, sel, *a, **k):
    keys = np.stack([c["FIELD_ID"], c["DATA_DESC_ID"]], axis=1)[sel]
    u = np.unique(keys, axis=0)
    GROUPS["chunks"] += 1
    GROUPS["groups"] += len(u)
    GROUPS["rows"] += int(sel.sum())
    GROUPS["whole"] += int(len(u) == 1 and bool(sel.all()))
    return _correct(ctx, c, sel, *a, **k)


applycal._correct = _count

for owner, name, tag, bc in (
    (core_ms_write.Table, "getcol", "w.getcol", True),
    (core_ms.Table, "getcol", "getcol", True),
    (core_writeback.WriteBack, "read", "wb.read", True),
    (core_writeback.WriteBack, "write", "wb.write", True),
    (core_writeback.WriteBack, "write_flags", "wb.write_flags", False),
    (applycal, "_read_chunk", "read_chunk", False),
    (applycal, "_compute_chunk", "compute_chunk", False),
    (applycal, "_keep_old", "keep_old", False),
    (applycal, "_correct", "correct", False),
    (applycal, "_weight_scale", "weight_scale", False),
    (applycal, "_reset_weights", "reset_weights", False),
    (applycal, "_median_over_channels", "median", False),
    (applycal, "_b_scale", "b_scale", False),
    (applycal, "_field_angles", "angles", False),
    (applycal, "applycal_groups", "applycal_groups", False),
    (cal_apply, "apply", "cal_apply", False),
):
    _wrap(owner, name, tag, bc)

T0 = time.perf_counter()


@atexit.register
def _dump():
    out = {k: v for k, v in sorted(TOT.items())}
    with open(os.environ["PROBE_OUT"], "w") as f:
        json.dump(
            {"total": time.perf_counter() - T0, "correct": GROUPS, "parts": out},
            f,
            indent=0,
        )


sys.exit(core_cli.main(sys.argv[1:]))
