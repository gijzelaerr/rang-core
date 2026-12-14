# SPDX-License-Identifier: MIT
"""Issue #517 profile, after research/results/df-rest-513/prof513.py:
wall-clock timers around calibrate's hot functions, per calibrate step, in
every process that imports this module (`sitecustomize.py`), so the child
lane (Gsec, Asec, F) is seen too.

Writes `$PROF517_OUT.<pid>.json` at the end of every step:
`{step: {function: [calls, inclusive seconds]}}`. Inclusive times nest (a
`prepare` holds its `_pre_apply`, that its `cal_apply.apply`). Timers only:
no result changes; time the stage without it.
"""

import contextlib
import json
import os
import time
from collections import defaultdict

from rang import (
    applycal,
    cal_apply,
    cal_chain,
    cal_chunks,
    cal_gain,
    cal_pol,
    core_flag,
    core_writeback,
)

_state = {"step": "-"}
_acc = defaultdict(lambda: defaultdict(lambda: [0, 0.0]))
_out = f"{os.environ['PROF517_OUT']}.{os.getpid()}.json"


def _timed(owner, name, label):
    orig = getattr(owner, name)

    def wrapper(*args, **kwargs):
        t0 = time.perf_counter()
        try:
            return orig(*args, **kwargs)
        finally:
            rec = _acc[_state["step"]][label]
            rec[0] += 1
            rec[1] += time.perf_counter() - t0

    setattr(owner, name, wrapper)


for owner, name in (
    (cal_pol._PolField, "prepare"),
    (cal_pol, "rotate"),
    (cal_gain, "frequency_averaged"),
    (cal_gain, "phase_only"),
    (cal_gain, "model_divided"),
    (cal_gain, "_pre_apply"),
    (cal_gain, "row_weights"),
    (cal_gain, "sigma_weights"),
    (cal_gain, "sigma_weights_rows"),  # the branch's (prof2)
    (cal_gain, "over_channels"),
    (cal_gain, "_weights_rows"),
    (cal_gain, "_weights"),
    (cal_gain._Field, "prepare"),
    (cal_apply, "apply"),
    (cal_apply, "pack"),
    (cal_chunks, "_load_averaged"),
    (cal_chunks, "_read"),
    (cal_chunks, "accumulate"),
    (cal_chunks, "accumulate_gauge"),
    (cal_chunks, "_averaged"),
    (cal_chunks, "gauge"),
    (applycal, "applycal"),
    (applycal, "_read_chunk"),
    (applycal, "_compute_chunk"),
    (applycal, "_correct"),
    (cal_chain, "flag_corrected"),
    (core_flag, "flag_rows"),
    (core_writeback.WriteBack, "read"),
    (core_writeback.WriteBack, "write"),
    (core_writeback.WriteBack, "read_rows"),
    (core_writeback.WriteBack, "write_flags"),
    (core_writeback.WriteBack, "ensure_column"),
    (core_writeback.WriteBack, "begin"),
    (core_writeback.WriteBack, "close"),
):
    if hasattr(owner, name):
        owner_name = getattr(owner, "__name__", str(owner)).replace("rang.", "")
        _timed(owner, name, f"{owner_name}.{name}")

_orig_profiled = cal_chain._profiled


@contextlib.contextmanager
def _profiled(step, say):
    _state["step"] = f"{step.get('type')} {step.get('name')}"
    try:
        with _orig_profiled(step, say) as prof:
            yield prof
    finally:
        _state["step"] = "-"
        with open(_out, "w") as f:
            json.dump(_acc, f, indent=1)


cal_chain._profiled = _profiled
