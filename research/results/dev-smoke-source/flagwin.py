# SPDX-License-Identifier: MIT
"""Second amendment, rang's side: flagwin.py SCRATCH STRATEGY.yaml -> SCRATCH/win.npz

The target scan's fixture DATA and flags on 60 baselines over 1.5 km through
rang.core_flag.flag_rows with the whole strategy; saves the window, the flags after
each step and the parsed steps for tricolour_win.py."""

import json
import sys
from pathlib import Path

import numpy as np
from rang import core_flag, core_ms

S = Path(sys.argv[1])
p = S / "fixtures/dev-smoke/dev-smoke.ms"
t = core_ms.open_table(p)
rows = np.flatnonzero(t.getcol("FIELD_ID") == 3)
r0, n = int(rows[0]), len(rows)
a1, a2 = t.getcol("ANTENNA1", r0, n), t.getcol("ANTENNA2", r0, n)
length = np.linalg.norm(t.getcol("UVW", r0, n), axis=1)
far = np.unique((a1 * 64 + a2)[(length > 1500) & (a1 != a2)])
pick = far[np.linspace(0, len(far) - 1, 60).astype(int)]
k = np.flatnonzero(np.isin(a1 * 64 + a2, pick))
data = np.concatenate(
    [
        t.getcol("DATA", r0 + s, 4096)[np.isin(np.arange(s, s + 4096), k)]
        for s in range(0, n - n % 4096, 4096)
    ]
    + [
        t.getcol("DATA", r0 + n - n % 4096, n % 4096)[
            np.isin(np.arange(n - n % 4096, n), k)
        ]
    ]
)
flag = np.concatenate(
    [
        t.getcol("FLAG", r0 + s, min(4096, n - s))[
            np.isin(np.arange(s, min(s + 4096, n)), k)
        ]
        for s in range(0, n, 4096)
    ]
)
w = core_ms.open_table(p / "SPECTRAL_WINDOW")
pos = np.asarray(core_ms.open_table(p / "ANTENNA").getcol("POSITION"))
steps = core_flag.parse_strategy(Path(sys.argv[2]).read_text())
steps = steps["strategies"] if isinstance(steps, dict) else steps
r = core_flag.flag_rows(
    data,
    flag,
    a1[k],
    a2[k],
    t.getcol("TIME", r0, n)[k],
    pos,
    np.asarray(w.getcol("CHAN_FREQ")).ravel(),
    np.asarray(w.getcol("CHAN_WIDTH")).ravel(),
    np.array([9, 10, 11, 12]),
    steps,
)
np.savez_compressed(
    S / "win.npz",
    intensity=r["intensity"],
    steps=json.dumps(steps),
    **{"after_" + name: f for name, f in r["stages"].items()},
)
z = abs(r["intensity"][:, 0])
gsm = slice(184, 188)
print(
    "window",
    z.shape,
    "median |pol. intensity| 184-187:",
    np.median(z[..., gsm]),
    "100-170:",
    np.median(z[..., 100:170]),
)
for name, f in r["stages"].items():
    print(
        name,
        "flagged 184-187",
        round(float(f[..., gsm].mean()), 4),
        "elsewhere (100-170)",
        round(float(f[..., 100:170].mean()), 4),
    )
