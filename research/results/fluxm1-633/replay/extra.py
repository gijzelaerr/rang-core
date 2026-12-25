# SPDX-License-Identifier: MIT
"""fluxm1-633 replay, beside the reading: RF replay against R, and R replay against rW-1 by hash.

Run on nash once after the chain (formatted for the repo afterwards; the logic is unchanged)."""

import hashlib
import json
import sys

sys.argv = ["x"]
sys.path.insert(0, "/home/gijs/rang-data/outputs/20261225-chain/fluxm1/scripts")
import numpy as np
import replay as r

J = r.J
out = {}
p = json.loads((r.Q / "pairs/flux-rF-1-R.json").read_text())
rows = p["rows"]
x = np.array(r.m1(J / "rF/replay/image", rows))
o = np.array([q["O"]["M1"] for q in rows])
out["rF_replay_over_R_flux_m1"] = float(np.median(x / o))
out["archived_rF_over_R"] = p["M1_median_ratio"]
y = np.array(r.m1(J / "rW/replay/image", rows))
out["rF_replay_over_rW_replay"] = float(np.median(x / y))


def h(f):
    return hashlib.sha256(open(f, "rb").read()).hexdigest()


fin = r.ARCH["rW"] / r.FINAL
same = {}
for f in sorted((J / "rW/replay").glob("image-*.fits")):
    same[f.name] = h(f) == h(fin / f.name)
out["rW_replay_fits_equal_archived"] = same
r.dump(J / "extra.json", out)
print(json.dumps(out))
