"""Issue #509 timing: #485's bench (research/results/df-solve-485/b485.py,
the same problem, seed and outputs) with the extension loaded from a given
file, so that both arms are frozen copies and one Python runs both.

    python b509.py PYD NT NCH REPS OUT
"""

import hashlib
import importlib.util
import os
import sys
import time

import numpy as np

PYD = sys.argv[1]
spec = importlib.util.spec_from_file_location("_core", PYD)
ext = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ext)
NANT = 64
NT, NCH, REPS, OUT = int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), sys.argv[5]
rng = np.random.default_rng(485)
p, q = np.triu_indices(NANT, 1)
a1 = np.tile(p, NT).astype(np.uint32)
a2 = np.tile(q, NT).astype(np.uint32)
nrow = len(a1)
tb = np.zeros(nrow, np.uint32)
dl = 0.03 * (rng.normal(size=(NANT, 2)) + 1j * rng.normal(size=(NANT, 2)))
m = np.zeros((nrow, NCH, 4), np.complex64)
m[..., 0] = 2.0
m[..., 3] = 2.0
m[..., 1] = 0.3
m[..., 2] = 0.3
d = m.copy()
d[..., 1] += (dl[a1, 0] * 2.0 + np.conj(dl[a2, 1]) * 2.0)[:, None]
d[..., 2] += (dl[a1, 1] * 2.0 + np.conj(dl[a2, 0]) * 2.0)[:, None]
for r0 in range(0, nrow, 256):  # float32 noise in row blocks (memory)
    blk = d[r0 : r0 + 256]
    blk += 0.05 * (
        rng.standard_normal(blk.shape, np.float32)
        + 1j * rng.standard_normal(blk.shape, np.float32)
    )
data = d.view(np.float32).reshape(-1)
model = m.view(np.float32).reshape(-1)
w = rng.uniform(0.5, 1.5, nrow * NCH * 4).astype(np.float32)
fl = (rng.uniform(size=nrow * NCH * 4) < 0.05).astype(np.uint8)
fr = np.zeros(nrow, np.uint8)
n = NCH
times = []
for r in range(REPS):
    dd = np.zeros(4 * n * NANT)
    ff = np.zeros(2 * n * NANT, np.uint8)
    vr = np.zeros(2 * n * NANT)
    vi = np.zeros(2 * n * NANT)
    chi2 = np.zeros(n)
    neq = np.zeros(n)
    npar = np.zeros(n)
    ga = np.zeros(n, np.int64)
    t0 = time.perf_counter()
    ext.cal_df_solve(
        nrow, NCH, 1, NANT, data, model, w, fl, fr, a1, a2, tb, 4, True, [0],
        dd, ff, vr, vi, chi2, neq, npar, ga,
    )  # fmt: skip
    times.append(time.perf_counter() - t0)
h = hashlib.sha256()
for a in (dd, ff, chi2, neq, npar, ga):
    h.update(np.ascontiguousarray(a).tobytes())
hv = hashlib.sha256()
for a in (vr, vi):
    hv.update(np.ascontiguousarray(a).tobytes())
np.savez(OUT + ".npz", vr=vr, vi=vi, chi2=chi2, neq=neq, npar=npar, flags=ff)
print(f"ext={PYD} mtime={time.ctime(os.path.getmtime(PYD))}", flush=True)
print(
    f"NT={NT} NCH={NCH} npar={int(npar.max())} times="
    + " ".join(f"{t:.3f}" for t in times)
    + f" median={np.median(times):.3f} hash={h.hexdigest()[:16]} var={hv.hexdigest()[:16]}",
    flush=True,
)
