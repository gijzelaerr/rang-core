# SPDX-License-Identifier: MIT
"""The dev_fixtures build order of 45f4a148 on a small MS (issue #514).

`tools/dev_fixtures.py` at 45f4a148 deep-copied the source without rows,
removed every main-table column outside its small-column list, added rows,
then added the large columns again with managers of their own. This script
does the same without the averaging, with python-casacore, and prints the
SHA-256 of every main-table column as casacore reads it back:

    python builder_order.py <source.ms> <out.ms>
"""

import hashlib
import json
import shutil
import sys
from pathlib import Path

import casacore.tables as ct
import numpy as np

SMALL = [
    "ANTENNA1",
    "ANTENNA2",
    "ARRAY_ID",
    "DATA_DESC_ID",
    "EXPOSURE",
    "FEED1",
    "FEED2",
    "FIELD_ID",
    "FLAG_ROW",
    "INTERVAL",
    "OBSERVATION_ID",
    "PROCESSOR_ID",
    "SCAN_NUMBER",
    "STATE_ID",
    "TIME",
    "TIME_CENTROID",
    "UVW",
]


def column_hashes(ms):
    t = ct.table(str(ms), readonly=True, ack=False)
    out = {}
    for c in sorted(t.colnames()):
        v = np.ascontiguousarray(t.getcol(c))
        out[c] = hashlib.sha256(v.tobytes()).hexdigest()
    t.close()
    return out


def main(source, out):
    source, out = Path(source).resolve(), Path(out)
    src = ct.table(str(source), readonly=True, ack=False)
    nrow = src.nrows()
    sel = src.selectrows(np.arange(nrow))
    sel.copy(str(out), deep=True, valuecopy=True, copynorows=True)
    sel.close()
    dst = ct.table(str(out), readonly=False, ack=False)
    removed = [c for c in dst.colnames() if c not in SMALL]
    for c in removed:
        dst.removecols(c)
    dst.addrows(nrow)
    for val in src.getkeywords().values():
        if isinstance(val, str) and val.startswith("Table: "):
            sub = Path(val[len("Table: ") :])
            target = out / sub.name
            shutil.rmtree(target)
            st = ct.table(str(sub), readonly=True, ack=False)
            st.copy(str(target), deep=True, valuecopy=True)
            st.close()
    nchan, ncorr = src.getcell("DATA", 0).shape

    def arr(col, value, vtype, tile):
        desc = ct.makearrcoldesc(
            col, value, valuetype=vtype, shape=[nchan, ncorr], ndim=2
        )
        dm = {
            "TYPE": "TiledColumnStMan",
            "NAME": f"Tiled_{col}",
            "SPEC": {
                "DEFAULTTILESHAPE": np.array([ncorr, min(nchan, tile), 64], np.int32)
            },
        }
        dst.addcols(ct.maketabdesc([desc]), dm)

    big = [c for c in ("DATA", "MODEL_DATA", "CORRECTED_DATA") if c in src.colnames()]
    for c in big:
        arr(c, 0j, "complex", 64)
    arr("FLAG", False, "boolean", 256)
    if "WEIGHT_SPECTRUM" in src.colnames():
        arr("WEIGHT_SPECTRUM", 0.0, "float", 128)
        big.append("WEIGHT_SPECTRUM")
    for c in ("WEIGHT", "SIGMA"):
        desc = ct.makearrcoldesc(c, 0.0, valuetype="float", shape=[ncorr], ndim=1)
        dst.addcols(
            ct.maketabdesc([desc]),
            {"TYPE": "StandardStMan", "NAME": f"SSM_{c}", "SPEC": {}},
        )
    for c in SMALL + big + ["FLAG", "WEIGHT", "SIGMA"]:
        dst.putcol(c, src.getcol(c))
    dst.flush()
    dminfo = {
        v["NAME"]: [v["TYPE"], v["SEQNR"], sorted(v["COLUMNS"])]
        for v in dst.getdminfo().values()
    }
    dst.close()
    src.close()
    print(
        json.dumps(
            {"removed": removed, "dminfo": dminfo, "sha256": column_hashes(out)},
            indent=1,
        )
    )


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
