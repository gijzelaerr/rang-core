# SPDX-License-Identifier: MIT
"""calwt-l0-48 (#48), research/calwt-l0-48.md E: the state of an MS's columns.

    python cl48_state.py MS OUT.json COLUMN [COLUMN ...]

Per column: SHA-256 of its values read in row order (chunks of 20,000 rows,
C order, the dtype rang's reader returns), its shape and dtype; for WEIGHT,
SIGMA and WEIGHT_SPECTRUM also the number of values that are not exactly 1;
for FLAG the flagged fraction. Also whether SIGMA_SPECTRUM and CORRECTED_DATA
exist. Read only."""

import hashlib
import json
import sys
import time

import numpy as np
from rang import core_ms

STEP = 20000
ONES = ("WEIGHT", "SIGMA", "WEIGHT_SPECTRUM", "SIGMA_SPECTRUM")


def main(ms, out, *columns):
    t0 = time.perf_counter()
    result = {"ms": ms, "columns": {}}
    with core_ms.open_table(ms) as t:
        names = t.colnames()
        n = t.nrows
        result["rows"] = n
        result["has"] = {c: c in names for c in ("SIGMA_SPECTRUM", "CORRECTED_DATA")}
        for c in columns:
            if c not in names:
                result["columns"][c] = None
                continue
            h = hashlib.sha256()
            not_one = 0
            flagged = 0
            cells = 0
            shape = dtype = None
            for s in range(0, n, STEP):
                v = np.ascontiguousarray(t.getcol(c, s, min(STEP, n - s)))
                shape, dtype = v.shape[1:], str(v.dtype)
                h.update(v.tobytes())
                cells += v.size
                if c in ONES:
                    not_one += int(np.count_nonzero(v != 1))
                if c == "FLAG":
                    flagged += int(np.count_nonzero(v))
            r = {
                "sha256": h.hexdigest(),
                "cell_shape": list(shape),
                "dtype": dtype,
                "cells": cells,
            }
            if c in ONES:
                r["not_one"] = not_one
            if c == "FLAG":
                r["flagged_fraction"] = flagged / cells
            result["columns"][c] = r
            print(c, json.dumps(r), flush=True)
    result["seconds"] = time.perf_counter() - t0
    with open(out, "w") as fh:
        json.dump(result, fh, indent=1)


if __name__ == "__main__":
    main(*sys.argv[1:])
