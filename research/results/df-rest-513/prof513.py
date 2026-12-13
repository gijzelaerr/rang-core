# SPDX-License-Identifier: MIT
"""Issue #513 profile: run `rang-core` with wall-clock timers around the
functions the issue names and their surroundings, per calibrate step.

Usage: PROF513_OUT=<file.json> python prof513.py <rang-core arguments>

Writes `{step: {function: [calls, inclusive seconds, cells]}}`; `cells` is
rows x channels of the data a `prepare` returned (0 for the others).
Inclusive times nest (a `load` holds its `prepare`, a `prepare` its
`_pre_apply`). Timers only: no result changes; time the stage without it.
"""

import json
import os
import sys
import time
from collections import defaultdict

import numpy as np
from rang import cal_chain, cal_chunks, cal_gain, cal_pol

_state = {"step": "-"}
_acc = defaultdict(lambda: defaultdict(lambda: [0, 0.0, 0]))


def _timed(owner, name, label, cells=False):
    orig = getattr(owner, name)

    def wrapper(*args, **kwargs):
        t0 = time.perf_counter()
        out = orig(*args, **kwargs)
        rec = _acc[_state["step"]][label]
        rec[0] += 1
        rec[1] += time.perf_counter() - t0
        if cells and isinstance(out, dict) and "data" in out:
            shape = np.shape(out["data"])
            rec[2] += int(shape[0]) * int(shape[1])
        return out

    setattr(owner, name, wrapper)


for owner, name, label, cells in (
    (cal_pol._PolField, "calwt_factor", "cal_pol._PolField.calwt_factor", False),
    (cal_pol._PolField, "prepare", "cal_pol._PolField.prepare", True),
    (cal_pol, "rotate", "cal_pol.rotate", False),
    (cal_pol, "table_angles", "cal_pol.table_angles", False),
    (cal_gain, "calwt_factor", "cal_gain.calwt_factor", False),
    (cal_gain, "frequency_averaged", "cal_gain.frequency_averaged", False),
    (cal_gain, "phase_only", "cal_gain.phase_only", False),
    (cal_gain, "model_divided", "cal_gain.model_divided", False),
    (cal_gain, "_pre_apply", "cal_gain._pre_apply", False),
    (cal_gain, "row_weights", "cal_gain.row_weights", False),
    (cal_gain, "sigma_weights", "cal_gain.sigma_weights", False),
    (cal_gain._Field, "prepare", "cal_gain._Field.prepare", True),
    (cal_chunks, "load", "cal_chunks.load", False),
    (cal_chunks, "_load_averaged", "cal_chunks._load_averaged", False),
    (cal_chunks, "whole_row_weights", "cal_chunks.whole_row_weights", False),
    (cal_chunks, "_read", "cal_chunks._read", False),
    (cal_chunks, "accumulate", "cal_chunks.accumulate", False),
    (cal_chunks, "accumulate_gauge", "cal_chunks.accumulate_gauge", False),
    (cal_chunks, "_averaged", "cal_chunks._averaged", False),
    (cal_chunks, "gauge", "cal_chunks.gauge", False),
    (cal_chunks.PassCache, "put", "cal_chunks.PassCache.put", False),
    (cal_chunks.PassCache, "get", "cal_chunks.PassCache.get", False),
):
    if hasattr(owner, name):
        _timed(owner, name, label, cells)

_orig_profiled = cal_chain._profiled


def _profiled(step, say):
    _state["step"] = f"{step.get('type')} {step.get('name')}"
    return _orig_profiled(step, say)


cal_chain._profiled = _profiled

if __name__ == "__main__":
    from rang import core_cli

    try:
        rc = core_cli.main(sys.argv[1:])
    finally:
        with open(os.environ["PROF513_OUT"], "w") as f:
            json.dump(_acc, f, indent=1)
    sys.exit(rc)
