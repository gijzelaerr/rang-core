# SPDX-License-Identifier: MIT
"""#535 diagnostic (research/sd-start-535.md section 2): delay error by iteration count,
seed 545, noiseless, +-180 deg, #534's gains (sim535.truth with seed 545).

    python trace535.py OUT   # OUT holds c5pa.ms (sim535.py builds it)
"""

import shutil
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sim535 as S
from rang import cal_selfcal, core_ms
from rang import core_ms_write as tables

out = Path(sys.argv[1])
seed = 545
work = out / "trace.ms"
if work.exists():
    shutil.rmtree(work)
shutil.copytree(out / "c5pa.ms", work)
c = S.columns(work, ["FIELD_ID", "TIME", "ANTENNA1", "ANTENNA2", "MODEL_TRUE", "FLAG"])
nant = 32
with core_ms.open_table(work / "SPECTRAL_WINDOW") as t:
    freq = np.asarray(t.getcol("CHAN_FREQ")[0], float)
rows = np.flatnonzero(c["FIELD_ID"] == S.FIELD)
model = c["MODEL_TRUE"][rows]
flag = np.asarray(c["FLAG"][rows], bool)
a1, a2 = c["ANTENNA1"][rows], c["ANTENNA2"][rows]
times, ti = np.unique(c["TIME"][rows], return_inverse=True)
ti = ti.reshape(-1)
rng = np.random.default_rng([seed, 180, 0])
g, tau = S.truth(rng, len(times), nant, freq, 180, 0.0)
data = S.corrupt(model, g, a1, a2, ti, 0.0, rng)
full = np.asarray(S.columns(work, ["DATA"])["DATA"])
full[rows] = data
w = np.zeros(full.shape, np.float32)
w[rows] = 1.0
with tables.open_table(work, readonly=False) as t:
    t.putcol("DATA", full)
    t.putcol("WEIGHT_SPECTRUM", w)
mid = len(freq) // 2
phi = np.angle(g[0, mid] / g[0, mid, 0])  # (ant, hand) rel refant at mid channel
watch = [(12, 0), (14, 1), (31, 0), (5, 0), (20, 1)]
print(
    "truth tau-ref (ns), start phase (deg):",
    [
        (
            a,
            h,
            round(float(tau[a, h] - tau[0, h]), 3),
            round(float(np.degrees(phi[a, h])), 1),
        )
        for a, h in watch
    ],
)
for it in (1, 2, 3, 4, 6, 8, 12, 20, 50):
    sol = cal_selfcal.solve(
        work,
        {"type": "Sd", "name": "Sd", "solint": "inf", "max_iterations": it},
        rows=rows,
        field_id=S.FIELD,
        input_column="DATA",
        model_column="MODEL_TRUE",
        weight_column="WEIGHT_SPECTRUM",
        refant=0,
        gain_clip=(0.5, 2.0),
    )
    d = np.asarray(sol.delays).reshape(-1, nant, 2)[0]
    err = (d - d[0]) - (tau - tau[0])
    gg = np.asarray(sol.gains)[0, mid]  # (ant, 2)?
    ph = np.angle(gg / gg[0]) if gg.ndim == 2 else None
    perr = np.degrees(np.angle(np.exp(1j * (ph - phi)))) if ph is not None else None
    print(
        it,
        [
            (
                round(float(err[a, h]), 3),
                None if perr is None else round(float(perr[a, h]), 1),
            )
            for a, h in watch
        ],
    )
