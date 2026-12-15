# SPDX-License-Identifier: MIT
import sys
from pathlib import Path

import numpy as np
from rang import cal_apply, core_ms
from rang.formats import caltable

work = Path(sys.argv[1])
out = Path(sys.argv[2])
z = np.load(out / "casa_edge.npz")
tabs = [caltable.read(out / "edge.G"), caltable.read(out / "edge.B")]
for t in tabs:
    print(t.kind, sorted(set(t.column("TIME")))[:3], t.nrows)
with core_ms.open_table(work / "work.ms" / "SPECTRAL_WINDOW") as sw:
    freq = np.asarray(sw.getcol("CHAN_FREQ")[0], float)
# input flags: CASA's output flags include table flags; use DATA flags = output flags (tables unflagged?)
cd, fl = cal_apply.apply(
    z["d"], z["fl"], z["t"], z["a1"], z["a2"], freq, tabs, field_id=0, interp="linear"
)
live = ~z["fl"]
rel = np.abs(cd - z["cd"]) / np.maximum(np.abs(z["cd"]).max(-1, keepdims=True), 1e-30)
print(
    "flags equal",
    np.array_equal(fl, z["fl"]),
    "median",
    np.median(rel[live]),
    "max",
    rel[live].max(),
)
