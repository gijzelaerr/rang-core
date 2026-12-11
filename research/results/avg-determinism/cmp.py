# SPDX-License-Identifier: MIT
"""Compare two dev_bench outputs (`--keep`) element by element: every table
of `run/calibrate/` (main table, every column) and the MS copy's
CORRECTED_DATA, MODEL_DATA and FLAG (in row blocks), with python-casacore.

python cmp.py A B OUT.json

Per column: equal, or the cells that differ, the largest |a - b| and
|a - b| / |b| (over the differing cells, |b| > 0)."""

import json
import sys
from pathlib import Path

import numpy as np
from casacore import tables

STEP = 20000
MS_COLUMNS = ("CORRECTED_DATA", "MODEL_DATA", "FLAG")


class Acc:
    def __init__(self):
        self.cells = self.size = 0
        self.max_abs = self.max_rel = 0.0

    def add(self, x, y):
        self.size += x.size
        if x.dtype.kind not in "fc":
            self.cells += int((x != y).sum())
            return
        same = (x == y) | (np.isnan(x) & np.isnan(y))
        n = int((~same).sum())
        if not n:
            return
        self.cells += n
        d = np.abs(x.astype(np.complex128) - y)[~same]
        b = np.abs(y.astype(np.complex128))[~same]
        self.max_abs = max(self.max_abs, float(d.max()))
        nz = b > 0
        if nz.any():
            self.max_rel = max(self.max_rel, float((d[nz] / b[nz]).max()))

    def result(self):
        if not self.cells:
            return "equal"
        return {
            "cells": self.cells,
            "of": self.size,
            "max_abs": self.max_abs,
            "max_rel": self.max_rel,
        }


def table_columns(a, b, columns=None, step=None):
    out = {}
    ta, tb = tables.table(str(a), ack=False), tables.table(str(b), ack=False)
    try:
        if ta.nrows() != tb.nrows():
            return {"rows": [ta.nrows(), tb.nrows()]}
        names = columns or sorted(set(ta.colnames()) | set(tb.colnames()))
        for name in names:
            if name not in ta.colnames() or name not in tb.colnames():
                out[name] = "missing"
                continue
            acc = Acc()
            n = ta.nrows()
            s = step or n
            try:
                for r in range(0, n, s):
                    k = min(s, n - r)
                    x = np.asarray(ta.getcol(name, r, k))
                    y = np.asarray(tb.getcol(name, r, k))
                    if x.shape != y.shape:
                        raise ValueError(f"shape {x.shape} != {y.shape}")
                    acc.add(x, y)
            except (RuntimeError, ValueError, TypeError) as exc:
                out[name] = f"unread: {str(exc)[:120]}"
                continue
            out[name] = acc.result()
    finally:
        ta.close()
        tb.close()
    return out


def main(argv):
    a, b, dest = Path(argv[0]), Path(argv[1]), Path(argv[2])
    report = {"a": str(a), "b": str(b), "tables": {}, "ms": {}}
    cal = a / "run" / "calibrate"
    for t in sorted(p.parent for p in cal.glob("*/table.dat")):
        other = b / "run" / "calibrate" / t.name
        report["tables"][t.name] = (
            table_columns(t, other) if other.exists() else "missing in b"
        )
        print(t.name, json.dumps(report["tables"][t.name]), flush=True)
    ms_a = next(a.glob("*.ms"))
    ms_b = b / ms_a.name
    report["ms"] = table_columns(ms_a, ms_b, MS_COLUMNS, STEP)
    print("ms", json.dumps(report["ms"]), flush=True)
    dest.write_text(json.dumps(report, indent=1) + "\n")


if __name__ == "__main__":
    main(sys.argv[1:])
