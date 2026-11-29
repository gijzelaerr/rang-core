"""TS-P1 protocol 3 (research/ts-p1.md 16.2): the registered fact. Counts the
FLAG entries left unflagged in FLAG_ROW rows of a TS-P1 MS, read from the D:
copy, independently of fold_flagrow.sh, whose folded_entries must equal it.

    python frcount_flagrow.py MS
"""

import json
import sys

import numpy as np
from rang import core_ms

ms = sys.argv[1]
with core_ms.open_table(ms) as t:
    fr = t.getcol("FLAG_ROW").astype(bool)
    rows = np.flatnonzero(fr)
    new = 0
    for i in range(0, len(rows), 5000):
        f = t.getcol_rows("FLAG", rows[i : i + 5000])
        new += int(np.count_nonzero(~f))
print(
    json.dumps(
        {
            "ms": ms,
            "flag_row_rows": int(fr.sum()),
            "unflagged_entries_in_flag_row_rows": new,
        }
    )
)
