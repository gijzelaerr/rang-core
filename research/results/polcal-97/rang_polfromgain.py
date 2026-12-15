# SPDX-License-Identifier: MIT
"""rang's side of issue #97's polfromgain row: `cal_pol.polfromgain` on
CASA's own G table (casa_polfromgain.py), against CASA's result and CASA's
corrected copy. JSON on stdout.

    python rang_polfromgain.py WORK SOLINT
"""

import json
import sys
from pathlib import Path

import numpy as np
from rang import cal_pol
from rang.formats import caltable

work, solint = Path(sys.argv[1]), sys.argv[2]
ms = work / "work.ms"
res, corr = cal_pol.polfromgain(ms, work / f"pfg.G.{solint}")
casa = json.loads((work / f"pfg_casa.{solint}.json").read_text())
ref = caltable.read(work / f"pfg.Gcorr.{solint}")
out = {"solint": solint}
for name, entry in casa.items():
    for key, val in entry.items():
        mine = res[name][key]
        out[f"{name}/{key}"] = {
            "casa": val[1:3],
            "rang": mine[1:3],
            "abs_diff": [abs(mine[1] - val[1]), abs(mine[2] - val[2])],
        }
used = [a for a, f in res[next(iter(res))]["antennas"]["Spw0"].items() if f["ok"]]
out["antennas_used"] = len(used)
d = np.abs(corr.params - ref.params) / np.abs(ref.params)
out["corrected_rel_diff"] = {"median": float(np.median(d)), "max": float(d.max())}
out["corrected_flags_equal"] = bool(np.array_equal(corr.flags, ref.flags))
print(json.dumps(out, indent=1))
