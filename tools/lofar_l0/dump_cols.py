# SPDX-License-Identifier: MIT
"""Dump an MS's main-table columns with python-casacore to .npz (read probe
reference, research/lofar-l0.md section 4). Run with python -I in the oracle
image: dump_cols.py <ms> <out.npz> [columns...]"""

import sys

import casacore.tables as pt
import numpy as np

COLS = [
    "DATA",
    "MODEL_DATA",
    "FLAG",
    "WEIGHT_SPECTRUM",
    "UVW",
    "ANTENNA1",
    "ANTENNA2",
    "TIME",
    "FLAG_ROW",
]
ms, out = sys.argv[1], sys.argv[2]
want = sys.argv[3:] or COLS
t = pt.table(ms, ack=False)
arrays = {c: t.getcol(c) for c in want if c in t.colnames()}
np.savez(out, **arrays)
print({k: (v.dtype.str, v.shape) for k, v in arrays.items()})
