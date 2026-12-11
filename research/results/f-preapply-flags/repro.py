"""Issue #493 repro (research/results/f-preapply-flags/README.md).

CAL scans 1 and 3 (3 flagged), TGT scans 2 and 4.

Usage: python repro.py OUT_DIR {all|ANT[,ANT]} {noA|A|Avalid|Abefore} [MODE]
"""

import copy
import shutil
import sys
from pathlib import Path

import numpy as np

WT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(WT / "python"), str(WT / "tests")]

from rang import cal_chain, core_ms, core_ms_write
from rang.formats import caltable
from test_c2e_calibrate import calibrator_ms, reference_terms

root = Path(sys.argv[1])
bad_ants = (
    None
    if len(sys.argv) < 3 or sys.argv[2] == "all"
    else [int(a) for a in sys.argv[2].split(",")]
)
if root.exists():
    shutil.rmtree(root)
ms = calibrator_ms(root / "x.ms")
with core_ms.open_table(ms) as t:
    a1, a2 = t.getcol("ANTENNA1"), t.getcol("ANTENNA2")
    flag = t.getcol("FLAG")
    data = t.getcol("DATA")
n = len(a1)
integ = np.arange(n) // 6
scan = 1 + integ // 10  # 4 scans of 10 integrations
field = np.where(scan % 2 == 1, 0, 1).astype(np.int32)
# calibrator_ms scaled field 1 (integ >= 20) by 0.6: undo and redo for the new layout
old = integ >= 20
data[old] /= 0.6
data[field == 1] *= 0.6
bad = scan == 3
if bad_ants is not None:
    bad &= np.isin(a1, bad_ants) | np.isin(a2, bad_ants)
flag[bad] = True
with core_ms_write.open_table(ms, readonly=False) as t:
    t.putcol("FIELD_ID", field)
    t.putcol("SCAN_NUMBER", scan.astype(np.int32))
    t.putcol("FLAG", flag)
    t.putcol("DATA", data)

base = reference_terms()
K, G, B = (copy.deepcopy(t) for t in base[:3])
strategies = base[3]["strategies"]
F = copy.deepcopy(base[4])
mode = sys.argv[4] if len(sys.argv) > 4 else "linearvalid"
for t in (K, G, B):
    t["fields"] = [0]
B["interp"] = [mode, mode]
G["interp"] = [mode]
gsec = {
    **copy.deepcopy(G),
    "name": "Gsec",
    "fields": [1],
    "preapply": ["K", "B"],
    "interp": [mode, mode],
}
F["interp"] = [mode, mode]
F["minblperant"] = 2
gsec["minblperant"] = 2
a_term = {
    "type": "A",
    "name": "A2",
    "fields": [1],
    "tables": ["K", "B", "Gsec"],
    "gainfield": ["0", "0", "1"],
    "strategies": [],
}
variant = sys.argv[3] if len(sys.argv) > 3 else "A"
if variant == "Avalid":
    a_term["interp"] = mode
a_pre = {**a_term, "tables": ["K", "B"], "gainfield": ["0", "0"]}
if variant == "Abefore":
    terms = [K, G, B, a_pre, gsec, F]
else:
    terms = [K, G, B, gsec] + ([a_term] if variant.startswith("A") else []) + [F]
out = root / "tables"
res = cal_chain.run(ms, terms, out_dir=out, weight_column="WEIGHT", masks=None)


def show(name):
    t = caltable.read(out / name)
    fl = t.flags[:, 0, :].any(-1)
    rows = list(
        zip(t.column("FIELD_ID"), t.column("SCAN_NUMBER"), t.column("ANTENNA1"), fl)
    )
    print(name, [(int(f), int(s), int(a), bool(x)) for f, s, a, x in rows])


for nm in ("K", "G", "Gsec", "F.append"):
    show(nm)
for s in res["steps"]:
    if s["type"] == "A":
        print(
            "A flagged",
            s.get("flagged"),
            s["applied"]["cells_flagged_before"],
            s["applied"]["cells_flagged_after"],
        )
with core_ms.open_table(ms) as t:
    fl = t.getcol("FLAG")
    print("gcal flagged fraction after chain", fl[field == 1].mean())
