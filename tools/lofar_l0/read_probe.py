# SPDX-License-Identifier: MIT
"""Read probe (research/lofar-l0.md section 4): snelkat's reader against a
python-casacore dump, bit for bit; or the refusal it gives.
    read_probe.py <ms> <casacore.npz | -> [--json out]"""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python"))
from snel import core_ms

ms, ref = sys.argv[1], sys.argv[2]
res = {"ms": ms, "columns": {}}
try:
    t = core_ms.open_table(ms)
except Exception as e:  # noqa: BLE001
    res["open"] = f"refused: {type(e).__name__}: {e}"
    t = None
if t is not None:
    res["open"] = "ok"
    refs = np.load(ref) if ref != "-" else {}
    names = (
        list(refs.keys())
        if ref != "-"
        else ["DATA", "WEIGHT_SPECTRUM", "FLAG", "UVW", "TIME"]
    )
    for c in names:
        try:
            got = t.getcol(c)
        except Exception as e:  # noqa: BLE001
            res["columns"][c] = f"refused: {type(e).__name__}: {e}"
            continue
        if ref == "-":
            res["columns"][c] = f"read {got.dtype} {got.shape}"
            continue
        want = refs[c]
        same = (
            got.shape == want.shape
            and got.dtype == want.dtype
            and (got.tobytes() == want.tobytes())
        )
        res["columns"][c] = (
            "bit-identical"
            if same
            else f"DIFFERS {got.dtype}{got.shape} vs {want.dtype}{want.shape}"
        )
res["pass"] = res["open"] == "ok" and all(
    v in ("bit-identical",) or v.startswith("read ") for v in res["columns"].values()
)
text = json.dumps(res, indent=1)
if len(sys.argv) > 4 and sys.argv[3] == "--json":
    Path(sys.argv[4]).write_text(text)
print(text)
