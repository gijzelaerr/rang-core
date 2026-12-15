"""datastats.py MS OUT.json: DATA summary of a rebuilt cal2.ms (no original to diff against),
and whether the last DATA tile's padding rows are zero in table.f0_TSM0."""

import json
import sys
from pathlib import Path

import numpy as np
from rang import core_ms

ms = Path(sys.argv[1])
with core_ms.open_table(str(ms)) as t:
    nrow = int(t.nrows)
    acc = {
        "finite": 0,
        "cells": 0,
        "unflagged": 0,
        "max_abs": 0.0,
        "sum_abs_unflagged": 0.0,
        "zero_cells": 0,
    }
    for r0 in range(0, nrow, 50_000):
        n = min(50_000, nrow - r0)
        d = np.asarray(t.getcol("DATA", r0, n))
        f = np.asarray(t.getcol("FLAG", r0, n))
        a = np.abs(d.astype(np.complex128))
        acc["cells"] += d.size
        acc["finite"] += int(np.isfinite(d).sum())
        acc["zero_cells"] += int((d == 0).sum())
        acc["unflagged"] += int((~f).sum())
        acc["max_abs"] = max(acc["max_abs"], float(a.max()))
        acc["sum_abs_unflagged"] += float(a[~f].sum())
rows_per_tile = 64
tile_bytes = 2 * 256 * rows_per_tile * 8
size = (ms / "table.f0_TSM0").stat().st_size
used = nrow - (nrow // rows_per_tile) * rows_per_tile
pad_bytes = (rows_per_tile - used) * 2 * 256 * 8 if used else 0
with open(ms / "table.f0_TSM0", "rb") as fh:
    fh.seek(size - tile_bytes)
    last = fh.read()
acc.update(
    {
        "nrow": nrow,
        "f0_TSM0_bytes": size,
        "tiles": size // tile_bytes,
        "rows_in_last_tile": used,
        "padding_bytes": pad_bytes,
        "padding_nonzero_bytes_if_row_major_tail": int(
            np.count_nonzero(np.frombuffer(last[-pad_bytes:], np.uint8))
        )
        if pad_bytes
        else 0,
    }
)
Path(sys.argv[2]).write_text(json.dumps(acc, indent=1) + "\n")
print(acc)
