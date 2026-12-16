# SPDX-License-Identifier: MIT
"""caracal-compare-430 R2 staging: SHA-256 of an MS's DATA (complex64 bytes, row-major
(row, chan, corr)), read in blocks of rows, with the row count. Recorded as R2's input.

    python datahash.py MS OUT.json
"""

import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
from casacore.tables import table

BLOCK = 4000


def main(ms, out):
    t0 = time.perf_counter()
    h = hashlib.sha256()
    t = table(ms, ack=False)
    n = t.nrows()
    for r0 in range(0, n, BLOCK):
        k = min(BLOCK, n - r0)
        h.update(
            np.ascontiguousarray(t.getcol("DATA", r0, k), dtype=np.complex64).tobytes()
        )
    res = {
        "ms": ms,
        "rows": n,
        "data_sha256": h.hexdigest(),
        "seconds": time.perf_counter() - t0,
    }
    Path(out).write_text(json.dumps(res, indent=1))
    print(json.dumps(res))


if __name__ == "__main__":
    main(*sys.argv[1:3])
