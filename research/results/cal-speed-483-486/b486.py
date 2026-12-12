"""Issue #486 timing: rang._core.cal_gain_solve (diag.rs) on a synthetic
MeerKAT-shaped problem (64 antennas, 2016 baselines, NT time bins of one
dump, NCH channels in one frequency bin: NT intervals of 2016*NCH cells),
a fixed iteration count (stop criterion 0). Prints wall times and a hash."""

import hashlib
import sys
import time

import numpy as np
from rang import core

ext = core.extension()
NANT, NT, NCH, ITER, KIND, REPS = (
    64,
    int(sys.argv[1]),
    int(sys.argv[2]),
    50,
    int(sys.argv[3]),
    int(sys.argv[4]),
)
rng = np.random.default_rng(486)
p, q = np.triu_indices(NANT, 1)
nbl = len(p)
a1 = np.tile(p, NT).astype(np.uint32)
a2 = np.tile(q, NT).astype(np.uint32)
tb = np.repeat(np.arange(NT), nbl).astype(np.uint32)
nrow = len(a1)
g = np.exp(1j * rng.uniform(-1, 1, (NT, NANT, 2))) * rng.uniform(
    0.8, 1.2, (NT, NANT, 2)
)
m = np.zeros((nrow, NCH, 4), np.complex64)
m[..., 0] = 10 + rng.normal(size=(nrow, NCH))
m[..., 3] = 9 + rng.normal(size=(nrow, NCH))
gp, gq = g[tb, a1], g[tb, a2]
d = np.zeros_like(m)
d[..., 0] = gp[:, None, 0] * m[..., 0] * np.conj(gq[:, None, 0])
d[..., 3] = gp[:, None, 1] * m[..., 3] * np.conj(gq[:, None, 1])
d += (0.5 * (rng.normal(size=d.shape) + 1j * rng.normal(size=d.shape))).astype(
    np.complex64
)
data = d.view(np.float32).reshape(-1)
model = m.view(np.float32).reshape(-1)
w = np.ones(nrow * NCH * 4, np.float32)
fl = np.zeros(nrow * NCH * 4, np.uint8)
fr = np.zeros(nrow, np.uint8)
fb = np.zeros(NCH, np.uint32)
ng = NT * NANT
times = []
for r in range(REPS):
    gains = np.zeros(4 * ng)
    flags = np.zeros(ng, np.int8)
    snr = np.zeros(2 * ng, np.float32)
    err = np.zeros(2 * ng, np.float32)
    t0 = time.perf_counter()
    it, frac = ext.cal_gain_solve(
        nrow,
        NCH,
        NT,
        1,
        NANT,
        data,
        w,
        model,
        fl,
        fr,
        a1,
        a2,
        tb,
        fb,
        KIND,
        ITER,
        0.0,
        1.0,
        -1,
        gains,
        flags,
        snr,
        err,
    )
    times.append(time.perf_counter() - t0)
h = hashlib.sha256(
    gains.tobytes() + flags.tobytes() + snr.tobytes() + err.tobytes()
).hexdigest()[:16]
print(
    f"cells/interval={nbl * NCH} intervals={NT} kind={KIND} iters={it} hash={h} times="
    + " ".join(f"{t:.3f}" for t in times)
    + f" median={np.median(times):.3f}"
)
