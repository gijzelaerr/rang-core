# SPDX-License-Identifier: MIT
"""SHA-256 of every column of an MS main table, over all rows (P9 identity)."""

import hashlib
import json
import sys

import numpy as np
from rang import core_ms

out = {}
for ms in sys.argv[1:]:
    res = {}
    with core_ms.open_table(ms) as t:
        n = t.nrows
        for c in sorted(t.colnames()):
            h = hashlib.sha256()
            try:
                for s in range(0, n, 20000):
                    v = np.ascontiguousarray(t.getcol(c, s, min(20000, n - s)))
                    h.update(str((v.dtype.str, v.shape[1:])).encode())
                    h.update(
                        v.tobytes() if v.dtype != object else repr(v.tolist()).encode()
                    )
                res[c] = h.hexdigest()
            except Exception as exc:  # noqa: BLE001
                res[c] = f"unreadable: {exc}"
    out[ms] = res
json.dump(out, sys.stdout, indent=1)
