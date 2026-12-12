"""Issue #476 timing: rang._core.cal_apply (core/src/cal/apply.rs) on a
synthetic MeerKAT-shaped chunk: 64 antennas (2,016 baselines), NT dumps of
8 s, NCH channels from channel FIRST of a 4,096-channel band, corrected by
a chain: K (one slot, one channel), B (one slot, 4,096 channels, 2 % of
them flagged), G (one slot per 8 dumps, one channel), T (one slot per dump,
one channel), Df (one slot, 4,096 channels); with CHAIN = gt only G and T.
Prints the wall times and a hash of the corrected data and flags.

    python b476.py NT NCH FIRST CHAIN REPS
"""

import hashlib
import sys
import time

import numpy as np
from rang import core

ext = core.extension()
NANT, NBAND = 64, 4096
NT, NCH, FIRST = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
CHAIN, REPS = sys.argv[4], int(sys.argv[5])
rng = np.random.default_rng(476)
p, q = np.triu_indices(NANT, 1)
a1 = np.tile(p, NT).astype(np.uint32)
a2 = np.tile(q, NT).astype(np.uint32)
t = np.repeat(1000.0 + 8.0 * np.arange(NT), len(p))
nrow = len(a1)
freq = 0.856e9 + 0.856e9 * np.arange(NBAND) / NBAND
data = np.empty((nrow, NCH, 4), np.complex64)
for r0 in range(0, nrow, 256):  # row blocks (memory)
    shape = data[r0 : r0 + 256].shape
    data[r0 : r0 + 256] = rng.standard_normal(shape, np.float32) + 1j * (
        rng.standard_normal(shape, np.float32)
    )
flag = (rng.uniform(size=(nrow, NCH, 4)) < 0.05).astype(np.uint8)

# kind codes of apply.rs: B 0, K 1, G 3, T 4, Df 5; npar 2 except T.
B, K, G, T, DF = 0, 1, 3, 4, 5


def term(kind, nslot, nchan_sol):
    npar = 1 if kind == T else 2
    times = 1000.0 + 8.0 * NT * (np.arange(nslot) + 0.5) / nslot
    n = NANT * nslot * nchan_sol * npar
    if kind == K:
        par = rng.normal(0.0, 2.0, n).astype(np.float32)
    else:
        scale = 0.03 if kind == DF else 1.0
        offset = 0.0 if kind == DF else 1.0
        z = offset + scale * 0.2 * (rng.normal(size=n) + 1j * rng.normal(size=n))
        par = z.astype(np.complex64).view(np.float32)
    fl = np.zeros(n, np.uint8)
    if kind == B:
        fl[rng.uniform(size=n) < 0.02] = 1
    sol = freq if nchan_sol == NBAND else freq[[NBAND // 2]]
    return {
        "kind": kind,
        "npar": npar,
        "start": np.arange(NANT + 1) * nslot,
        "time": np.tile(times, NANT),
        "par": par,
        "flag": fl,
        "freq": sol,
        "kref": freq[NBAND // 2],
    }


terms = [term(G, max(1, NT // 8), 1), term(T, NT, 1)]
if CHAIN == "full":
    terms = [term(K, 1, 1), term(B, 1, NBAND)] + terms + [term(DF, 1, NBAND)]
elif CHAIN != "gt":
    raise SystemExit("CHAIN is full or gt")


def offsets(key):
    return np.concatenate([[0], np.cumsum([len(x[key]) for x in terms])]).astype(
        np.uint64
    )


def cat(key, dtype):
    return np.ascontiguousarray(np.concatenate([x[key] for x in terms]), dtype)


nterm = len(terms)
packed = (
    np.asarray([x["kind"] for x in terms], np.uint32),
    np.zeros(nterm, np.uint32),  # time interpolation: linear
    np.zeros(nterm, np.uint32),  # frequency interpolation: linear
    np.asarray([x["npar"] for x in terms], np.uint32),
    np.asarray([x["kref"] for x in terms], np.float64),
    cat("start", np.uint64),
    offsets("time"),
    cat("time", np.float64),
    offsets("par"),
    cat("par", np.float32),
    offsets("flag"),
    cat("flag", np.uint8),
    offsets("freq"),
    cat("freq", np.float64),
)
out = np.empty_like(data)
out_flag = np.empty(data.shape, np.uint8)
times = []
for _ in range(REPS):
    t0 = time.perf_counter()
    ext.cal_apply(
        data, flag, t, a1, a2, freq, NANT, *packed, 0, 0, out, out_flag, FIRST
    )
    times.append(time.perf_counter() - t0)
h = hashlib.sha256()
h.update(out.tobytes())
h.update(out_flag.tobytes())
print(
    f"{NT}x{NCH}@{FIRST} {CHAIN} "
    + " ".join(f"{x:.3f}" for x in times)
    + f" s median {np.median(times):.3f} hash {h.hexdigest()[:16]}"
)
