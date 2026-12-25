# SPDX-License-Identifier: MIT
"""fast-subminor-r3: the replayed R/target.ms against #430 R3's receipts (amendment 1, item 3a).

    python fingerprint.py TARGET_MS OUT.json

The receipts record no hash of R/target.ms. They do record, in R3/run/post/gainflag.json,
the FLAG cells of R/target.ms (rows x channels x correlations) and their flagged fraction
(gainflag.py's count over 50,000-row blocks). This reads the same column the same way,
and the row count, with the flagged count exactly (fraction times cells, rounded).
"""

import json
import sys
from pathlib import Path

from casacore.tables import table

ms, out = sys.argv[1:]
ref = json.loads(
    (
        Path(__file__).resolve().parents[1]
        / "caracal-compare-430/R3/run/post/gainflag.json"
    ).read_text()
)["flags"]
t = table(ms, ack=False)
n = t.nrows()
cells = flagged = 0
for start in range(0, n, 50000):
    k = min(50000, n - start)
    f = t.getcol("FLAG", start, k)
    flagged += int(f.sum())
    cells += f.size
t.close()
ref_flagged = round(ref["flagged_fraction"]["target"] * ref["cells"])
res = {
    "rows": n, "cells": cells, "flagged": flagged, "flagged_fraction": flagged / cells,
    "ref_cells": ref["cells"], "ref_flagged": ref_flagged,
    "ref_flagged_fraction": ref["flagged_fraction"]["target"],
    "equal": cells == ref["cells"] and flagged == ref_flagged,
}  # fmt: skip
Path(out).write_text(json.dumps(res, indent=1) + "\n")
print(json.dumps(res))
