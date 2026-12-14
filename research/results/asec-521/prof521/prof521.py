# SPDX-License-Identifier: MIT
"""Issue #521 profile: cal-hot-517's timers (`prof517.py`, copied beside
this file in the run root) and timers on what the branch adds to the A
step: `FlagAhead.tap` (the copies out of applycal's chunks; it holds the
waits for a running flag call), `FlagAhead.take`, `_flag_wait` (the waits)
and `core_flag.flag_rows_untimed` (the flag calls on the worker threads:
their seconds overlap each other and the apply, so they are not a share of
the step's wall time). On main the added names do not exist and only
prof517's timers run."""

import prof517
from rang import cal_chain, core_flag

for owner, name in (
    (getattr(cal_chain, "FlagAhead", None), "tap"),
    (getattr(cal_chain, "FlagAhead", None), "take"),
    (getattr(cal_chain, "FlagAhead", None), "__init__"),
    (cal_chain, "_flag_wait"),
    (core_flag, "flag_rows_untimed"),
):
    if owner is not None and hasattr(owner, name):
        owner_name = getattr(owner, "__name__", str(owner)).replace("rang.", "")
        prof517._timed(owner, name, f"{owner_name}.{name}")
