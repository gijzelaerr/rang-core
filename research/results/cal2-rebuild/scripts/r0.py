"""r0.py SRC MS OUT_DIR: floor-5's R0 gate (floor_tests.prep) on a rebuilt cal2.ms, against
research/results/imaging-floor/prep-meta.json (made from the workstation's cal2.ms)."""

import importlib.util
import json
import sys
from pathlib import Path

src, ms, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
spec = importlib.util.spec_from_file_location(
    "floor_tests", src / "examples/floor_tests.py"
)
ft = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ft)
ft.MS_A = ms
ft.prep(out)
new = json.loads((out / "prep" / "meta.json").read_text())
ref = json.loads((src / "research/results/imaging-floor/prep-meta.json").read_text())
rec = {}
for k in (
    "nrow",
    "active",
    "noise_c",
    "sigma_part_at_median_weight",
    "gridding_weight_sum",
):
    a, b = new.get(k), ref.get(k)
    rec[k] = {
        "rebuild": a,
        "workstation": b,
        "rel": None if a is None or b is None else abs(a - b) / max(abs(b), 1e-300),
    }
(out / "r0.json").write_text(json.dumps(rec, indent=1) + "\n")
print(json.dumps(rec))
