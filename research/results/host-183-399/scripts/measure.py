"""#183 occupancy read on an S-band cut (research/sband-known-rfi-183.md, host section).

Per baseline-length bin and channel: cells, flagged cells (all correlations), and on the
parallel hands the sum of |V(t+1) - V(t)|^2 over consecutive dumps of one baseline in one
scan where both cells are unflagged (the time-differenced rms, insensitive to the
uncalibrated bandpass shape over 20 MHz). Autocorrelations are left out.
Usage: measure.py MS OUT.json
"""

import json
import sys
import time

import numpy as np
from casacore import tables as ct

BAND = (2483.5, 2495.0)
NEIGH = ((2463.5, 2483.5), (2495.0, 2515.0))
EDGES = [0, 200, 500, 1000, 2000, 4000, 1e9]

ms, out = sys.argv[1], sys.argv[2]
t0 = time.time()
t = ct.table(ms, readonly=True, ack=False, lockoptions="autonoread")
spw = ct.table(ms + "/SPECTRAL_WINDOW", readonly=True, ack=False)
f = spw.getcell("CHAN_FREQ", 0) / 1e6
w = np.abs(spw.getcell("CHAN_WIDTH", 0)) / 1e6
nch = f.size
a1 = t.getcol("ANTENNA1")
a2 = t.getcol("ANTENNA2")
tm = t.getcol("TIME")
sc = t.getcol("SCAN_NUMBER")
uvw = t.getcol("UVW")
frow = t.getcol("FLAG_ROW")
blen = np.sqrt((uvw**2).sum(1))
cross = a1 != a2
nb = len(EDGES) - 1
ntot = np.zeros((nb, nch))
nflg = np.zeros((nb, nch))
ssq = np.zeros((nb, nch))
npair = np.zeros((nb, nch))
utimes = np.unique(tm)
prev = None
for ti in utimes:
    rows = np.flatnonzero(tm == ti)
    r0, n = rows[0], rows.size
    assert rows[-1] == r0 + n - 1, "dump rows not contiguous"
    flag = t.getcol("FLAG", r0, n) | frow[r0 : r0 + n, None, None]
    data = t.getcol("DATA", r0, n)[:, :, [0, -1]]
    key = a1[r0 : r0 + n] * 1000 + a2[r0 : r0 + n]
    m = cross[r0 : r0 + n]
    b = np.digitize(blen[r0 : r0 + n], EDGES) - 1
    for bi in range(nb):
        s = m & (b == bi)
        if not s.any():
            continue
        ntot[bi] += s.sum() * flag.shape[2]
        nflg[bi] += flag[s].sum(axis=(0, 2))
    cur = {
        "scan": sc[r0],
        "key": key,
        "data": data,
        "flag": flag[:, :, [0, -1]],
        "b": b,
        "m": m,
    }
    if prev is not None and prev["scan"] == cur["scan"]:
        idx = {k: i for i, k in enumerate(prev["key"])}
        j = np.array([idx.get(k, -1) for k in key])
        ok = (j >= 0) & m
        i_cur = np.flatnonzero(ok)
        i_prev = j[ok]
        d = cur["data"][i_cur] - prev["data"][i_prev]
        good = ~(cur["flag"][i_cur] | prev["flag"][i_prev])
        p2 = np.where(good, np.abs(d) ** 2, 0.0)
        for bi in range(nb):
            s = b[i_cur] == bi
            ssq[bi] += p2[s].sum(axis=(0, 2))
            npair[bi] += good[s].sum(axis=(0, 2))
    prev = cur


def chans(lo, hi):
    # channels overlapping [lo, hi] MHz, as the preset selects them
    return np.flatnonzero((f + w / 2 > lo) & (f - w / 2 < hi))


band = chans(*BAND)
neigh = np.concatenate([chans(*NEIGH[0]), chans(*NEIGH[1])])
neigh = np.setdiff1d(neigh, band)


def summary(sel_b):
    T = ntot[sel_b].sum(0)
    F = nflg[sel_b].sum(0)
    S = ssq[sel_b].sum(0)
    N = npair[sel_b].sum(0)
    rms = np.sqrt(np.where(N > 0, S / np.maximum(N, 1), np.nan))
    occ = lambda c: float(F[c].sum() / T[c].sum()) if T[c].sum() else None
    med = lambda c: float(np.nanmedian(rms[c])) if np.isfinite(rms[c]).any() else None
    rb, rn = med(band), med(neigh)
    return {
        "cells_band": float(T[band].sum()),
        "occ_band": occ(band),
        "occ_neigh": occ(neigh),
        "unflagged_pairs_band": float(N[band].sum()),
        "dv_rms_band_median": rb,
        "dv_rms_neigh_median": rn,
        "dv_rms_ratio": (rb / rn) if (rb and rn) else None,
        "dv_rms_band_max_over_neigh": (float(np.nanmax(rms[band])) / rn)
        if (rn and np.isfinite(rms[band]).any())
        else None,
    }


res = {
    "ms": ms,
    "nchan": int(nch),
    "f_lo": float(f[0]),
    "f_hi": float(f[-1]),
    "band_chans": [int(band[0]), int(band[-1])] if band.size else None,
    "neigh_chans": int(neigh.size),
    "dumps": int(utimes.size),
    "edges_m": EDGES[:-1],
    "all": summary(slice(None)),
    "by_bin": {},
}
for bi in range(nb):
    res["by_bin"][f"{EDGES[bi]:g}-{EDGES[bi + 1]:g}"] = summary([bi])
# occupancy in 5 MHz bins over the sub-band, all cross baselines
T = ntot.sum(0)
F = nflg.sum(0)
lo = np.floor(f[0] / 5) * 5
bins5 = []
for x in np.arange(lo, f[-1], 5.0):
    c = chans(x, x + 5)
    c = c[(f[c] >= x) & (f[c] < x + 5)]
    if c.size:
        bins5.append([float(x), float(F[c].sum() / T[c].sum())])
res["occ_5mhz"] = bins5
np.savez_compressed(
    out.replace(".json", ".npz"),
    f=f,
    ntot=ntot,
    nflg=nflg,
    ssq=ssq,
    npair=npair,
    edges=np.array(EDGES),
)
res["seconds"] = round(time.time() - t0, 1)
with open(out, "w") as fh:
    json.dump(res, fh, indent=1)
print(json.dumps({k: res[k] for k in ("ms", "band_chans", "all", "seconds")}, indent=1))
