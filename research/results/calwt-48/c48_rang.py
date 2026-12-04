# SPDX-License-Identifier: MIT
"""calwt-48 (#48), research/calwt-48.md O1: rang's side and the comparison.

    python c48_rang.py write S_DIR RANG_DIR      # copy S1-S3, rang.initweights.ones
    python c48_rang.py compare RANG_DIR EXP_DIR OUT.json
    python c48_rang.py weights MS_A MS_B         # WEIGHT_SPECTRUM max rel. difference

`compare` reads rang's MSs with rang's reader and CASA's exports
(`c48_casa.py export`: EXP_DIR/<S>-before.npz, <S>-casa.npz)."""

import hashlib
import json
import shutil
import sys
from pathlib import Path

import numpy as np

from rang import core_ms, core_writeback, initweights

CASES = ("S1", "S2", "S3")
COLUMNS = ("WEIGHT", "SIGMA", "WEIGHT_SPECTRUM", "SIGMA_SPECTRUM", "FLAG", "FLAG_ROW")


def _read(ms):
    with core_ms.open_table(ms) as t:
        names = t.colnames()
        out = {c: t.getcol(c) for c in COLUMNS if c in names}
        data = t.getcol("DATA")
    out["DATA_sha256"] = hashlib.sha256(
        np.ascontiguousarray(data).tobytes()
    ).hexdigest()
    return out


def write(s_dir, rang_dir):
    s_dir, rang_dir = Path(s_dir), Path(rang_dir)
    rang_dir.mkdir(parents=True, exist_ok=True)
    out = {}
    for case in CASES:
        ms = rang_dir / f"{case}.ms"
        for p in (ms, ms.with_name(ms.name + ".flagversions")):
            if p.exists():
                shutil.rmtree(p)
        shutil.copytree(s_dir / f"{case}.ms", ms)
        before = _read(ms)["DATA_sha256"]
        with core_writeback.WriteBack(ms, stage="calwt-48") as w:
            out[case] = initweights.ones(w)
        out[case]["data_unchanged"] = _read(ms)["DATA_sha256"] == before
    print(json.dumps(out, indent=1))


def compare(rang_dir, exp_dir, out_path):
    result = {}
    for case in CASES:
        mine = _read(Path(rang_dir) / f"{case}.ms")
        casa = np.load(Path(exp_dir) / f"{case}-casa.npz")
        before = np.load(Path(exp_dir) / f"{case}-before.npz")
        present = json.loads(str(casa["present"]))
        row = {
            "casa_data_unchanged": str(casa["DATA_sha256"])
            == str(before["DATA_sha256"])
        }
        for c in COLUMNS:
            if c not in mine and not present[c]:
                row[c] = "absent on both"
                continue
            if c not in mine or not present[c]:
                vals = mine.get(c)
                row[c] = {
                    "rang": "absent" if vals is None else "present",
                    "casa": "present" if present[c] else "absent",
                    "rang_all_one": None if vals is None else bool((vals == 1).all()),
                }
                continue
            a = np.asarray(mine[c])
            b = np.asarray(casa[c]).astype(a.dtype)
            row[c] = {
                "shape_equal": a.shape == b.shape,
                "identical": bool(np.array_equal(a, b)),
            }
        result[case] = row
    Path(out_path).write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=1))


def weights(a, b):
    """WEIGHT_SPECTRUM and WEIGHT of MS `a` against `b`, unflagged cells of `a`,
    read in row blocks."""
    out = {}
    with core_ms.open_table(a) as ta, core_ms.open_table(b) as tb:
        n = ta.nrows
        for col in ("WEIGHT_SPECTRUM", "WEIGHT"):
            cells, worst, ident, med = 0, 0.0, True, []
            for s in range(0, n, 20000):
                k = min(20000, n - s)
                wa = ta.getcol(col, s, k).astype(np.float64)
                wb = tb.getcol(col, s, k).astype(np.float64)
                ident &= bool(np.array_equal(wa, wb))
                if col == "WEIGHT_SPECTRUM":
                    ok = ~ta.getcol("FLAG", s, k) & (wb > 0)
                else:
                    ok = wb > 0
                rel = np.abs(wa - wb)[ok] / wb[ok]
                cells += int(ok.sum())
                if rel.size:
                    worst = max(worst, float(rel.max()))
                    med.append(float(np.median(wb[ok])))
            out[col] = {"cells": cells, "max_rel": worst, "identical_all_cells": ident,
                        "median_of_block_medians": float(np.median(med)) if med else None}  # fmt: skip
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    cmd = sys.argv[1]
    {"write": write, "compare": compare, "weights": weights}[cmd](*sys.argv[2:])
