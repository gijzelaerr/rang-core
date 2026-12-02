# SPDX-License-Identifier: MIT
"""add_data.py MS: a DATA column equal to CORRECTED_DATA, which `rang-core selfcal`
needs to accept the dev-img-3k cut (the cut leaves DATA out; selfcal reads
CORRECTED_DATA). For research/selfcal-sensitivity.md."""

import sys

import numpy as np
from rang import core_ms, core_ms_write

with core_ms.open_table(sys.argv[1]) as s:
    n = s.nrows
    shape = list(s.getcol("CORRECTED_DATA", 0, 1).shape[1:])
t = core_ms_write.open_table(sys.argv[1], readonly=False)
t.addcols(
    core_ms_write.maketabdesc(
        [core_ms_write.makearrcoldesc("DATA", 0j, shape=shape, valuetype="complex")]
    ),
    {
        "TYPE": "TiledColumnStMan",
        "NAME": "Tiled_DATA",
        "SPEC": {"DEFAULTTILESHAPE": [shape[1], 64, 64]},
    },
)
for start in range(0, n, 4032):
    v = t.getcol("CORRECTED_DATA", start, min(4032, n - start))
    t.putcol("DATA", np.ascontiguousarray(v), start, len(v))
t.flush()
t.close()
