"""Post hoc (research/selfcal-solint-auto-121.md section 6): Sp's and Sa's solves at s1 = 2,
delta 0.5 deg, solint inf, from the drawn phases ("uniform") and from phases referred to the first
integration ("zero"), at 50 and 500 iterations.

    python sp_iterations.py OUT     # OUT of sim121.py (its work.ms); writes nothing
"""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sim121 as s
from rang import cal_selfcal, core_ms
from rang import core_ms_write as tables

work = str(Path(sys.argv[1]) / "work.ms")
c = s.columns(work, ["FIELD_ID", "TIME", "ANTENNA1", "ANTENNA2", "MODEL_TRUE", "FLAG"])
rows = np.flatnonzero(c["FIELD_ID"] == 3)
model = c["MODEL_TRUE"][rows]
a1, a2 = c["ANTENNA1"][rows], c["ANTENNA2"][rows]
times, ti = np.unique(c["TIME"][rows], return_inverse=True)
ti = ti.reshape(-1)
nant = 32
with core_ms.open_table(work + "/ANTENNA") as t:
    nant = len(t.getcol("NAME"))
p1 = s.unit_power(model, np.asarray(c["FLAG"][rows], bool), a1, a2, ti, nant)
for start in ("uniform", "zero"):
    rng = np.random.default_rng([121, 5, 20])
    g = s.truth_gains(rng, len(times), nant, 0.5)
    if start == "zero":
        g = g * np.exp(-1j * np.angle(g[:1]))
    sigma = np.sqrt(p1) / 2.0
    data = s.corrupt(model, g, a1, a2, ti, sigma, rng)
    full = np.asarray(s.columns(work, ["DATA"])["DATA"])
    full[rows] = data
    with tables.open_table(work, readonly=False) as t:
        t.putcol("DATA", full)
    for kind, it in (("Sp", 50), ("Sp", 500), ("Sa", 50)):
        sol = cal_selfcal.solve(
            work,
            {"type": kind, "name": kind, "solint": "inf", "max_iterations": it},
            rows=rows,
            field_id=3,
            input_column="DATA",
            model_column="MODEL_TRUE",
            weight_column="WEIGHT_SPECTRUM",
            refant=0,
            gain_clip=(0.5, 2.0),
        )
        r = s.score(sol, ti, g, kind)
        print(
            start,
            kind,
            it,
            round(r["phase_median_deg"], 1),
            round(r["phase_p95_deg"], 1),
            sol.iterations,
            sol.converged_fraction,
        )
