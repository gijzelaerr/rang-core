"""The bench's inputs (b509.py's generation for NT=16, NCH=256), hashed per array."""

import hashlib

import numpy as np

NANT, NT, NCH = 64, 16, 256
rng = np.random.default_rng(485)
p, q = np.triu_indices(NANT, 1)
a1 = np.tile(p, NT).astype(np.uint32)
a2 = np.tile(q, NT).astype(np.uint32)
nrow = len(a1)
dl = 0.03 * (rng.normal(size=(NANT, 2)) + 1j * rng.normal(size=(NANT, 2)))
m = np.zeros((nrow, NCH, 4), np.complex64)
m[..., 0] = 2.0
m[..., 3] = 2.0
m[..., 1] = 0.3
m[..., 2] = 0.3
d = m.copy()
d[..., 1] += (dl[a1, 0] * 2.0 + np.conj(dl[a2, 1]) * 2.0)[:, None]
d[..., 2] += (dl[a1, 1] * 2.0 + np.conj(dl[a2, 0]) * 2.0)[:, None]
h = lambda a: hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()[:16]
print("numpy", np.__version__, "dl", h(dl), "signal", h(d))
for r0 in range(0, nrow, 256):
    blk = d[r0 : r0 + 256]
    blk += 0.05 * (
        rng.standard_normal(blk.shape, np.float32)
        + 1j * rng.standard_normal(blk.shape, np.float32)
    )
w = rng.uniform(0.5, 1.5, nrow * NCH * 4).astype(np.float32)
fl = (rng.uniform(size=nrow * NCH * 4) < 0.05).astype(np.uint8)
print("data", h(d), "model", h(m), "weight", h(w), "flag", h(fl))
