# SPDX-License-Identifier: MIT
"""apply-terms-516 (copied from asec-521): the main table's columns of an MS, one line each: name, dtype,
cell shape and the sha256 of its cells in row order (blocks of 16,384
rows); `mscols.py MS FLAG_SHA` also writes FLAG's sha256 over the whole
column to FLAG_SHA (the figure cal-hot-517's `flag.sha` holds: a hash of
the bytes in row order is the same in blocks)."""

import hashlib
import sys

import numpy as np
from rang import core_ms

BLOCK = 16384

with core_ms.open_table(sys.argv[1]) as t:
    n = len(t.getcol("ANTENNA1"))
    print(f"rows {n}")
    for name in sorted(t.colnames()):
        h = hashlib.sha256()
        dtype = shape = None
        try:
            for start in range(0, n, BLOCK):
                a = np.ascontiguousarray(t.getcol(name, start, min(BLOCK, n - start)))
                dtype, shape = a.dtype, a.shape[1:]
                h.update(a.tobytes())
        except Exception as error:  # noqa: BLE001 - a column the reader refuses
            print(f"{name} unread {type(error).__name__}: {error}")
            continue
        print(f"{name} {dtype} {shape} {h.hexdigest()}")
        if name == "FLAG" and len(sys.argv) > 2:
            with open(sys.argv[2], "w") as f:
                f.write(h.hexdigest() + "\n")
