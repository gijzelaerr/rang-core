# SPDX-License-Identifier: MIT
"""Write the tables of `tests/data/msv2-removed-cols` (issue #514):
StandardStMan tables after casacore removed columns, with casacore's cells
in `oracle.json`.

Needs python-casacore (3.8.1 wrote the committed bytes), so Linux:

    python tools/oracles/msv2-removed-cols/fixture.py <new-dir>

and copy `<new-dir>` over `tests/data/msv2-removed-cols`. Every table has 40
rows and one StandardStMan `SSM` with 512-byte buckets unless said otherwise.

  r0-base       nothing removed (the control)
  r1-mid        a scalar in the middle removed
  r2-many       scalars, a direct array, a string and an indirect array removed
  r3-builder    the dev_fixtures order: no rows, removecols, addrows, putcol
  r4-whole      two managers; every column of the second removed
  r5a-removed   two columns removed
  r5-readd      r5a closed and opened again, then a column added (it takes
                freed space in `SSM`)
  r6-first      the first column removed
  r7-index2     a column too wide for the free space added (a second bucket
                index), then two columns of the first index removed
  r8-index-gone the same column added, then every column of the first index
                removed (casacore drops the index and renumbers)
  r9-strings    one of two string columns removed, the strings spanning
                several string buckets
"""

import json
import shutil
import sys
from pathlib import Path

import casacore
import casacore.tables as ct
import numpy as np

NROW = 40
SPEC = {"BUCKETSIZE": 512}


def desc():
    return ct.maketabdesc(
        [
            ct.makescacoldesc("I", 0, valuetype="int"),
            ct.makescacoldesc("D", 0.0, valuetype="double"),
            ct.makescacoldesc("B", False, valuetype="bool"),
            ct.makearrcoldesc("W", 0.0, valuetype="float", shape=[4], options=5),
            ct.makescacoldesc("S", "", valuetype="string"),
            ct.makearrcoldesc("V", 0.0, valuetype="double", ndim=1),
            ct.makescacoldesc("T", 0.0, valuetype="double"),
            ct.makescacoldesc("F", False, valuetype="bool"),
            ct.makescacoldesc("X", 0.0, valuetype="float"),
            ct.makescacoldesc("Y", 0, valuetype="int"),
        ]
    )


def dminfo(split=False):
    cols = ["I", "D", "B", "W", "S", "V", "T", "F", "X", "Y"]
    if not split:
        groups = [("SSM", cols)]
    else:
        groups = [("SSM", cols[:6]), ("SSM2", cols[6:])]
    return {
        f"*{i + 1}": {
            "NAME": name,
            "TYPE": "StandardStMan",
            "SEQNR": i,
            "SPEC": SPEC,
            "COLUMNS": c,
        }
        for i, (name, c) in enumerate(groups)
    }


def fill(t):
    n = t.nrows()
    r = np.arange(n)
    values = {
        "I": (r * 7 - 3).astype(np.int32),
        "D": r * 0.25 + 1e9,
        "B": r % 3 == 0,
        "W": (r[:, None] + np.arange(4)[None, :] * 0.5).astype(np.float32),
        "S": [f"row-{i}" * (1 + i % 4) for i in r],
        "T": 5e9 + r * 8.0,
        "F": r % 5 == 1,
        "X": (r * 1.5).astype(np.float32),
        "Y": (1000 - r).astype(np.int32),
    }
    for name, v in values.items():
        if name in t.colnames():
            t.putcol(name, v)
    if "V" in t.colnames():
        for i in r:
            t.putcell("V", int(i), np.arange(1 + i % 3, dtype=np.float64) + i)


def make(path, split=False, nrow=NROW):
    return ct.table(str(path), desc(), nrow=nrow, dminfo=dminfo(split), ack=False)


def column(t, name):
    """One record for a column of equal shapes, else a record per cell."""
    if name != "V":
        return record(np.asarray(t.getcol(name)))
    return {"cells": [record(np.asarray(t.getcell(name, i))) for i in range(t.nrows())]}


def record(a):
    if a.dtype == object or a.dtype.kind in "US":
        return {"dtype": "str", "shape": list(a.shape), "values": a.ravel().tolist()}
    return {"dtype": str(a.dtype), "shape": list(a.shape), "values": a.ravel().tolist()}


def main(out):
    out = Path(out)
    out.mkdir(parents=True)

    t = make(out / "r0-base")
    fill(t)
    t.close()

    t = make(out / "r1-mid")
    fill(t)
    t.removecols("T")
    t.close()

    t = make(out / "r2-many")
    fill(t)
    for c in ["D", "W", "S", "V", "F"]:
        t.removecols(c)
    t.close()

    t = make(out / "r3-builder", nrow=0)
    for c in ["D", "W", "X", "B"]:
        t.removecols(c)
    t.addrows(NROW)
    fill(t)
    t.close()

    t = make(out / "r4-whole", split=True)
    fill(t)
    for c in ["T", "F", "X", "Y"]:
        t.removecols(c)
    t.close()

    t = make(out / "r5a-removed")
    fill(t)
    t.removecols(["D", "B"])
    t.close()
    # The column is added to the closed table, opened again, so the test can
    # do the same from r5a's bytes. No dminfo: casacore adds it to the first
    # manager that takes columns.
    shutil.copytree(out / "r5a-removed", out / "r5-readd")
    t = ct.table(str(out / "r5-readd"), readonly=False, ack=False)
    t.addcols(ct.makescacoldesc("N", 0, valuetype="int"))
    t.putcol("N", np.arange(NROW, dtype=np.int32) * 11)
    t.close()

    t = make(out / "r6-first")
    fill(t)
    t.removecols("I")
    t.close()

    wide = ct.makearrcoldesc("Z", 0.0, valuetype="double", shape=[3], options=5)
    zval = np.arange(NROW * 3, dtype=np.float64).reshape(NROW, 3) * 0.5

    t = make(out / "r7-index2")
    fill(t)
    t.addcols(wide)
    t.putcol("Z", zval)
    t.removecols("D")
    t.removecols("X")
    t.close()

    t = make(out / "r8-index-gone")
    fill(t)
    t.addcols(wide)
    t.putcol("Z", zval)
    for c in ["I", "D", "B", "W", "S", "V", "T", "F", "X", "Y"]:
        t.removecols(c)
    t.close()

    t = make(out / "r9-strings")
    fill(t)
    t.addcols(ct.makescacoldesc("S2", "", valuetype="string"))
    t.putcol("S", [f"long-{i}-" + "s" * (30 + 7 * (i % 5)) for i in range(NROW)])
    t.putcol("S2", [f"other-{i}-" + "q" * (25 + 3 * (i % 7)) for i in range(NROW)])
    t.removecols("S")
    t.removecols("T")
    t.close()

    oracle = {"versions": {"python-casacore": casacore.__version__}, "tables": {}}
    for case in sorted(p.name for p in out.iterdir() if p.is_dir()):
        t = ct.table(str(out / case), ack=False)
        oracle["tables"][case] = {
            "nrows": t.nrows(),
            "dminfo": {v["NAME"]: sorted(v["COLUMNS"]) for v in t.getdminfo().values()},
            "columns": {name: column(t, name) for name in t.colnames()},
        }
        t.close()
    # One line per column keeps the file small and the diff readable.
    lines = ['{"versions": ' + json.dumps(oracle["versions"]) + ', "tables": {']
    tables = list(oracle["tables"].items())
    for k, (case, e) in enumerate(tables):
        lines.append(f' "{case}": {{"nrows": {e["nrows"]},')
        lines.append('  "dminfo": ' + json.dumps(e["dminfo"]) + ",")
        lines.append('  "columns": {')
        cols = list(e["columns"].items())
        for j, (name, rec) in enumerate(cols):
            end = "," if j + 1 < len(cols) else ""
            lines.append(f'   "{name}": ' + json.dumps(rec, ensure_ascii=False) + end)
        lines.append("  }}" + ("," if k + 1 < len(tables) else ""))
    lines.append("}}")
    (out / "oracle.json").write_text(
        "\n".join(lines) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"{out}: {', '.join(oracle['tables'])}")


if __name__ == "__main__":
    main(sys.argv[1])
