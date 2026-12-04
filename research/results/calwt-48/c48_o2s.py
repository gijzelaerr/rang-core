# SPDX-License-Identifier: MIT
"""calwt-48 (#48), research/calwt-48.md amendment A3: O2 on S1 (SIGMA != 1,
SIGMA_SPECTRUM present). rang: `initweights.ones` (arm w) or nothing (control
c), then `rang.applycal` with CASA's G (a1chk/S1.G), gainfield J1939-6342,
linear, calwt true, every field, as the CASA call of c48_a1_spec.json.

    python c48_o2s.py MS G.table [--write]"""

import json
import sys

from rang import applycal, core_writeback, initweights

ms, table = sys.argv[1], sys.argv[2]
with core_writeback.WriteBack(ms, stage="calwt-48") as w:
    if "--write" in sys.argv:
        initweights.ones(w)
    s = applycal.applycal(
        ms,
        [table],
        interp=["linear"],
        gainfield=["J1939-6342"],
        calwt=[True],
        session=w,
    )
print(json.dumps({"weights_written": s["weights_written"], "rows": s["rows"]}))
