# SPDX-License-Identifier: MIT
"""Issue #450 step 2, measure first: time each phase of the CASA apply's
chunk loop per thread, with no change to rang's code.

    PROBE_OUT=phases.json [PROBE_SERIAL=1] python probe.py apply <cfg> <ms> --run-dir <dir>

Wraps `applycal._read_chunk` (MS thread), `_compute_chunk` (worker thread
when overlapped), `_keep_old`, `cal_apply.apply` (the Rust kernel and its
packing, called from `_compute_chunk`), `_field_angles`, and the MS
thread's time between two partials (the write of the previous one). Each
record: phase, thread, wall start, wall end, thread CPU seconds (the calling
thread only: the kernel's rayon threads are not in it). `PROBE_SERIAL=1`
runs the same loop with `overlap=False`.
"""

import atexit
import json
import os
import sys
import threading
import time

from rang import applycal, cal_apply, core_cli

REC = []
T0 = time.perf_counter()


def _wrap(mod, name, tag):
    f = getattr(mod, name)

    def g(*a, **k):
        t0, c0 = time.perf_counter(), time.thread_time()
        try:
            return f(*a, **k)
        finally:
            REC.append(
                (
                    tag,
                    threading.current_thread().name,
                    t0 - T0,
                    time.perf_counter() - T0,
                    time.thread_time() - c0,
                )
            )

    setattr(mod, name, g)


for mod, name, tag in (
    (applycal, "_read_chunk", "read"),
    (applycal, "_compute_chunk", "compute"),
    (applycal, "_keep_old", "keep_old"),
    (applycal, "_field_angles", "angles"),
    (cal_apply, "apply", "kernel"),
):
    _wrap(mod, name, tag)

_orig = applycal._inline_partials
SERIAL = os.environ.get("PROBE_SERIAL") == "1"


def _inline_partials(w, chunks, ctxs, overlap=True):
    gen = _orig(w, chunks, ctxs, overlap and not SERIAL)
    me = threading.current_thread().name
    REC.append(("loop_start", me, time.perf_counter() - T0, 0, len(chunks)))
    while True:
        t0, c0 = time.perf_counter(), time.thread_time()
        try:
            part = next(gen)
        except StopIteration:
            REC.append(("loop_end", me, time.perf_counter() - T0, 0, 0))
            return
        REC.append(
            ("next", me, t0 - T0, time.perf_counter() - T0, time.thread_time() - c0)
        )
        t0, c0 = time.perf_counter(), time.thread_time()
        yield part
        REC.append(
            ("write", me, t0 - T0, time.perf_counter() - T0, time.thread_time() - c0)
        )


applycal._inline_partials = _inline_partials


@atexit.register
def _dump():
    with open(os.environ["PROBE_OUT"], "w") as f:
        json.dump({"serial": SERIAL, "records": REC}, f)


sys.exit(core_cli.main(sys.argv[1:]))
