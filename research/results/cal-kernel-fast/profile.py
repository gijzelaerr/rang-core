# SPDX-License-Identifier: MIT
"""cal-kernel-fast (research/cal-kernel-fast.md, #414): selfcal-fastest's
profile.py (research/results/selfcal-fastest/) with the kept-state kernel
entry points (`cal_delay_offset_trace_kept`, `cal_delay_offset_solve_kept`)
timed as well; everything else as there.

selfcal-fastest (research/selfcal-fastest.md): run `rang-core` with
wall and CPU timers around the pieces of a selfcal Sd solve and apply,
without editing the package. Every timer records `perf_counter` and
`process_time` (CPU of the whole process; the solve and the apply run
alone in it, GeMClean is a subprocess) and a call count; nested timers
are inclusive.

Usage: python profile.py OUT.json -- <rang-core arguments>, or as a
`rang-core` for `tools/dev_bench.py` through `rang-core-profiled`
(OUT is then `$SELFCAL_PROFILE_DIR/<stage>-<pid>.json`).
"""

import atexit
import functools
import json
import os
import sys
import time

OUT = sys.argv[1]
assert sys.argv[2] == "--"
ARGS = sys.argv[3:]
if OUT.endswith("/"):
    OUT = f"{OUT}{ARGS[0] if ARGS else 'none'}-{os.getpid()}.json"
T = {}


def _add(name, wall, cpu, extra=None):
    t = T.setdefault(name, {"calls": 0, "wall": 0.0, "cpu": 0.0, "log": []})
    t["calls"] += 1
    t["wall"] += wall
    t["cpu"] += cpu
    t["log"].append([round(wall, 3), round(cpu, 3), extra])


def timed(name, fn, extra=None):
    @functools.wraps(fn)
    def wrap(*a, **k):
        w, c = time.perf_counter(), time.process_time()
        try:
            return fn(*a, **k)
        finally:
            _add(
                name,
                time.perf_counter() - w,
                time.process_time() - c,
                None if extra is None else extra(a, k),
            )

    return wrap


def patch(obj, attr, name, extra=None):
    setattr(obj, attr, timed(name, getattr(obj, attr), extra))


def dump():
    for t in T.values():
        t["cores"] = round(t["cpu"] / t["wall"], 2) if t["wall"] else None
    with open(OUT, "w") as f:
        json.dump(T, f, indent=1)


atexit.register(dump)

from rang import (
    cal_apply,
    cal_chunks,
    cal_delay,
    cal_gain,
    cal_selfcal,
    core,
    core_chunks,
    core_pipeline,
    core_writeback,
)


class _Ext:
    """The extension with its Sd kernel calls timed."""

    def __init__(self, ext):
        self._ext = ext
        self.cal_delay_offset_solve = timed("kernel.solve", ext.cal_delay_offset_solve)
        self.cal_delay_offset_trace = timed("kernel.trace", ext.cal_delay_offset_trace)
        self.cal_delay_offset_trace_kept = timed(
            "kernel.trace_kept", ext.cal_delay_offset_trace_kept
        )
        self.cal_delay_offset_solve_kept = timed(
            "kernel.solve_kept", ext.cal_delay_offset_solve_kept
        )

    def __getattr__(self, name):
        return getattr(self._ext, name)


_extension = core.extension
_wrapped = []


def extension():
    if not _wrapped:
        _wrapped.append(_Ext(_extension()))
    return _wrapped[0]


core.extension = extension  # `from rang import core` inside cal_delay.solve

patch(core_pipeline, "_selfcal_image", "image")
patch(core_pipeline, "_selfcal_model_rows", "model_setup")
patch(cal_selfcal, "solve", "selfcal.solve")
patch(cal_delay, "_solve_field", "solve_field")
patch(cal_chunks, "plan", "plan", lambda a, k: None)
patch(cal_chunks, "load", "load", lambda a, k: len(a[2].pos))
patch(core_chunks, "read_rows", "read_rows", lambda a, k: a[1])
patch(cal_gain, "_model_rows", "predict", lambda a, k: len(a[1]))
patch(cal_chunks, "whole_row_weights", "whole_row_weights")
patch(cal_delay, "solve", "delay.solve", lambda a, k: bool(k.get("trace")))
patch(cal_gain, "finite_cells", "finite_cells")
patch(cal_selfcal, "to_store", "to_store")
patch(cal_selfcal, "apply", "apply")
patch(cal_apply, "apply_jones", "apply.apply_jones")
patch(core_writeback.WriteBack, "read", "wb.read", lambda a, k: a[1])
patch(core_writeback.WriteBack, "_put", "wb.put", lambda a, k: a[1])
patch(core_writeback.WriteBack, "ensure_column", "wb.ensure_column", lambda a, k: a[1])

from rang import core_cli

sys.argv = ["rang-core", *ARGS]
w0, c0 = time.perf_counter(), time.process_time()
try:
    rc = core_cli.main()
finally:
    _add("total", time.perf_counter() - w0, time.process_time() - c0)
sys.exit(rc)
