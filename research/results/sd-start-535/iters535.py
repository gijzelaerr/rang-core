# SPDX-License-Identifier: MIT
"""#535 post hoc (research/sd-start-535.md section 5): both arms' scores after N iterations,
seed 548, one spread and s1.

    python iters535.py SPREAD S1 N1,N2,... OUT   # OUT holds c5pa.ms
"""

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import sim535 as S
from rang import cal_selfcal, core_ms
from rang import core_ms_write as tables

src = Path(sys.argv[4]) / "c5pa.ms"
work = Path(sys.argv[4]) / "iters.ms"
if work.exists():
    shutil.rmtree(work)
shutil.copytree(src, work)
c = S.columns(work, ["FIELD_ID", "TIME", "ANTENNA1", "ANTENNA2", "MODEL_TRUE", "FLAG"])
with core_ms.open_table(work / "SPECTRAL_WINDOW") as t:
    freq = np.asarray(t.getcol("CHAN_FREQ")[0], float)
rows = np.flatnonzero(c["FIELD_ID"] == S.FIELD)
model = c["MODEL_TRUE"][rows]
flag = np.asarray(c["FLAG"][rows], bool)
a1, a2 = c["ANTENNA1"][rows], c["ANTENNA2"][rows]
times, ti = np.unique(c["TIME"][rows], return_inverse=True)
ti = ti.reshape(-1)
nant = 32
p1 = S.unit_power(model, flag, a1, a2, ti, nant)
spread, s1 = int(sys.argv[1]), float(sys.argv[2])
rng = np.random.default_rng([548, spread, int(s1 * 10)])
g, tau = S.truth(rng, len(times), nant, freq, spread, S.DELTA_DEG)
sigma = np.sqrt(p1) / s1
data = S.corrupt(model, g, a1, a2, ti, sigma, rng)
full = np.asarray(S.columns(work, ["DATA"])["DATA"])
full[rows] = data
w = np.zeros(full.shape, np.float32)
w[rows] = 1 / sigma**2
with tables.open_table(work, readonly=False) as t:
    t.putcol("DATA", full)
    t.putcol("WEIGHT_SPECTRUM", w)
for it in [int(x) for x in sys.argv[3].split(",")]:
    for arm, extra in S.ARMS.items():
        sol = cal_selfcal.solve(
            work,
            {
                "type": "Sd",
                "name": "Sd",
                "solint": "inf",
                "max_iterations": it,
                **extra,
            },
            rows=rows,
            field_id=S.FIELD,
            input_column="DATA",
            model_column="MODEL_TRUE",
            weight_column="WEIGHT_SPECTRUM",
            refant=0,
            gain_clip=(0.5, 2.0),
        )
        s = S.score(sol, ti, g, tau)
        fl = np.asarray(sol.flags)
        print(
            it,
            arm,
            round(s["phase_median_deg"], 1),
            round(s["phase_p95_deg"], 1),
            round(s["delay_p95_ns"], 3),
            "flagged",
            round(float(fl.mean()), 3),
            "bins",
            sol.gains.shape[0],
            flush=True,
        )
