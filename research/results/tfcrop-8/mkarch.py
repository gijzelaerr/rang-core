# archive a few V8c probe planes with CASA 6.7.6.14's flags for a CASA-free test of the poly template (labelled probe)
import sys, json, base64

sys.path.insert(0, "C:/Users/gijsm/Worktrees/rang/tfcrop-8/python")
sys.path.insert(0, "C:/Users/gijsm/Worktrees/rang/tfcrop-8/tools/oracles/casa")
import numpy as np, tfcrop_readout as ro
from rang import tfcrop

C = "D:/rang/outputs/v8c-tfcrop-20261116/probes"
pick = [
    ("c12", "RO-p1", "p1", 1, 1, "cubB"),
    ("c12", "RO-p1", "p1", 1, 7, "x3"),
    ("c09", "RO-p1", "p1", 1, 0, "bp0"),
    ("c09", "RO-p7", "p7", 7, 1, "bp1"),
    ("c10", "RO-p7", "p7", 7, 0, "g0"),
]
out = []
for b, design, arm, m, gi, nm in pick:
    a, fl = ro.group_planes(f"{C}/{b}", design, arm)[gi]
    for p in range(len(a)):
        A = a[p].mean(0)
        F = tfcrop.robust_fit(A, np.ones(256, bool), "poly", m)
        g = tfcrop.row_flags(a[p] / F[None] - 1, np.ones(a[p].shape, bool), 3.0)
        if (g == fl[p]).all() and fl[p].sum() > 20:
            out.append(
                {
                    "probe": f"{b}.{arm}.{nm}",
                    "plane": p,
                    "maxnpieces": m,
                    "a": base64.b64encode(a[p].astype(np.float32).tobytes()).decode(),
                    "flag": base64.b64encode(np.packbits(fl[p])).decode(),
                    "shape": list(a[p].shape),
                }
            )
            print(b, nm, "plane", p, "casa flags", int(fl[p].sum()))
            break
json.dump(
    {
        "source": "V8c probes c09, c10, c12 (labelled probe), CASA 6.7.6.14 flagdata tfcrop flagdimension=freq extendflags=False; planes where research/v8d-tfcrop.md 8.1's template equals CASA",
        "planes": out,
    },
    open(sys.argv[1], "w"),
)
