"""#534 diagnostic (post hoc, research/sd-step-534.md section 5): per antenna and hand, the
delay error against truth and the starting phase, seed 545, +-180 deg, s1 10 and noiseless.

    python diag534.py OUT   # OUT holds c5pa.ms; this directory on PYTHONPATH
"""

import shutil
import sys
from pathlib import Path

import numpy as np
import sim534 as S
from rang import cal_selfcal, core_ms
from rang import core_ms_write as tables

out = Path(sys.argv[1])
seed = 545
work = out / "diag.ms"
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
p1 = S.unit_power(model, flag, a1, a2, ti, nant)
print(
    "BW ns^-1",
    (freq[-1] - freq[0] + (freq[1] - freq[0])) / 1e9,
    "1.43/BW",
    1.43 / ((freq[-1] - freq[0] + (freq[1] - freq[0])) / 1e9),
)
for spread, s1 in ((180, 10.0), (180, np.inf)):
    rng = np.random.default_rng([seed, spread, 0 if np.isinf(s1) else int(s1 * 10)])
    g, tau = S.truth(
        rng, len(times), nant, freq, spread, 0.0 if np.isinf(s1) else S.DELTA_DEG
    )
    sigma = np.sqrt(p1) / s1
    data = S.corrupt(model, g, a1, a2, ti, sigma, rng)
    full = np.asarray(S.columns(work, ["DATA"])["DATA"])
    full[rows] = data
    w = np.zeros(full.shape, np.float32)
    w[rows] = 1.0 if sigma == 0 else 1 / sigma**2
    with tables.open_table(work, readonly=False) as t:
        t.putcol("DATA", full)
        t.putcol("WEIGHT_SPECTRUM", w)
    phi0 = np.degrees(
        np.angle(g[0, len(freq) // 2] / g[0, len(freq) // 2, 0])
    )  # (ant,hand) rel refant
    for arm, extra in S.ARMS.items():
        sol = cal_selfcal.solve(
            work,
            {"type": "Sd", "name": "Sd", "solint": "inf", **extra},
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
        bad = np.abs(err) > 0.5
        print(
            spread,
            s1,
            arm,
            "bad (ant,hand):",
            [
                (
                    int(a),
                    int(h),
                    round(float(err[a, h]), 3),
                    round(float(phi0[a, h]), 1),
                )
                for a, h in zip(*np.nonzero(bad))
            ],
        )
shutil.rmtree(work)
# Output on the cloud container, 2026-12-15 (seed 545; (antenna, hand, delay error ns, start phase deg)):
# 180 10.0 D bad: (12,1,-0.657,-59.0) (18,1,1.297,-66.3) (20,0,0.65,-78.2) (23,1,1.015,-96.1)
#                 (29,1,1.235,-66.1) (30,0,1.031,-83.5) (31,0,0.652,-39.5)
# 180 10.0 L bad: (8,0,1.753,-64.3) (18,1,1.693,-66.3) (20,0,1.73,-78.2) (23,1,1.658,-96.1)
#                 (29,1,1.676,-66.1) (30,0,1.693,-83.5)
# 180 inf  D bad: (12,0,-1.671,165.9) (14,1,1.671,123.3) (31,0,-1.671,-167.2)
# 180 inf  L bad: (12,0,-1.67,165.9) (14,1,1.631,123.3) (31,0,-1.665,-167.2)
