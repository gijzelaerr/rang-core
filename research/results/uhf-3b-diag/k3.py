import sys

import numpy as np

sys.path.insert(0, "/home/gijs/Worktrees/rang/uhf-gate/python")
from rang.formats import caltable

R = "/home/gijs/rang-data/outputs/uhf-gate-20261126/D/R"
for arm, p in (
    ("rang", f"{R}/rang-run/calibrate/K"),
    ("casa", f"{R}/casa/tables/K"),
    ("rangKcross", f"{R}/rang-run/calibrate/Kcross"),
    ("casaKcross", f"{R}/casa/tables/Kcross"),
):
    t = caltable.read(p)
    v = t.params[..., 0].real.astype(np.float64).ravel()
    q = np.abs(v * 1000 - np.round(v * 1000))
    print(
        arm,
        "n",
        v.size,
        "max dist from 1ps grid",
        q.max(),
        "frac on grid(<1e-3)",
        (q < 1e-3).mean(),
        "examples",
        v[:6],
    )
