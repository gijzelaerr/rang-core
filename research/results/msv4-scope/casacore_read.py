# SPDX-License-Identifier: MIT
"""msv4-scope, extra check (research/msv4-scope.md section 7, post hoc): the
MSv2s rang wrote back, read by python-casacore 3.8.1 (WSL) instead of rang's
reader, against the source MSs:

    python casacore_read.py RUN_ROOT RUN_NAME CASE=SOURCE ...

Columns per DATA_DESC_ID (TaQL selection), bytes compared; writes
`RUN_ROOT/RUN_NAME/casacore-read.json`.
"""

import json
import sys
from pathlib import Path

import numpy as np
from casacore.tables import table, taql

COLUMNS = ["DATA", "FLAG", "WEIGHT", "WEIGHT_SPECTRUM", "SIGMA", "UVW", "TIME"]
COLUMNS += ["ANTENNA1", "ANTENNA2", "FIELD_ID", "SCAN_NUMBER", "CORRECTED_DATA"]


def columns(ms):
    out = {}
    with table(ms, ack=False) as t:
        names = set(t.colnames())
        for d in sorted(set(t.getcol("DATA_DESC_ID").tolist())):
            sub = taql(f"select from $t where DATA_DESC_ID == {d}")
            for c in COLUMNS:
                if c in names:
                    out[(d, c)] = np.asarray(sub.getcol(c))
            sub.close()
    with table(f"{ms}/ANTENNA", ack=False) as a:
        out[("ANTENNA", "NAME")] = np.asarray(a.getcol("NAME"))
        out[("ANTENNA", "POSITION")] = a.getcol("POSITION")
    return out


def main():
    root, run = Path(sys.argv[1]), sys.argv[2]
    result = {}
    for arg in sys.argv[3:]:
        case, src = arg.split("=", 1)
        a = columns(str(root / "in" / src))
        b = columns(str(root / run / f"{case}.back.ms"))
        rec = {"keys_equal": sorted(map(str, a)) == sorted(map(str, b))}
        for k in a:
            if k not in b:
                rec[str(k)] = "absent in rang's MS"
                continue
            x, y = a[k], b[k]
            if x.dtype.kind in "US":
                rec[str(k)] = "match" if x.tolist() == y.tolist() else "mismatch"
            else:
                same = x.dtype == y.dtype and x.shape == y.shape
                rec[str(k)] = (
                    "match" if same and x.tobytes() == y.tobytes() else "mismatch"
                )
        result[case] = rec
        print(case, {k: v for k, v in rec.items() if v != "match"} or "all match")
    (root / run / "casacore-read.json").write_text(json.dumps(result, indent=1) + "\n")


if __name__ == "__main__":
    main()
