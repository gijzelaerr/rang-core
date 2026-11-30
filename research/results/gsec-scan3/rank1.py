import sys

import numpy as np
from rang.core_ms import open_table

ms = sys.argv[1]
t = open_table(ms)
f = t.getcol("FIELD_ID")
sel = np.flatnonzero(f == 2)
a1 = t.getcol("ANTENNA1")[sel]
a2 = t.getcol("ANTENNA2")[sel]
s = t.getcol("SCAN_NUMBER")[sel]
d = t.getcol("DATA")[sel]
fl = t.getcol("FLAG")[sel]
uvw = t.getcol("UVW")[sel]
m = t.getcol("MODEL_DATA")[sel]
print("MODEL field2 unique sample", np.unique(m[::997, ::37, 0])[:5])
nant = 64
for scan in (3, 5):
    r = (s == scan) & (a1 != a2) & (np.hypot(uvw[:, 0], uvw[:, 1]) > 150)
    for c in (0,):
        v = np.where(fl[r][..., c], 0, d[r][..., c])
        w = (~fl[r][..., c]).astype(float)
        V = np.zeros((nant, nant), complex)
        W = np.zeros((nant, nant))
        np.add.at(V, (a1[r], a2[r]), v.sum(1))
        np.add.at(W, (a1[r], a2[r]), w.sum(1))
        Vm = np.where(W > 0, V / np.maximum(W, 1), 0)
        Vm = Vm + Vm.conj().T
        Wm = W + W.T
        A = np.abs(Vm)
        # robust: per antenna median |V|
        ok = Wm > 0
        print(f"scan {scan} corr {c}: baselines with data {ok.sum() // 2}")
        # simple rank-1 via ALS (StEFCal)
        g = np.ones(nant, complex)
        for it in range(500):
            gn = np.array(
                [
                    (Wm[i] * Vm[i] * g).sum()
                    / max((Wm[i] * np.abs(g) ** 2).sum(), 1e-30)
                    for i in range(nant)
                ]
            )
            g = 0.5 * (g + gn)
        R = np.where(ok, Vm - np.outer(g, g.conj()), 0)
        ra = np.sqrt((Wm * np.abs(R) ** 2).sum(1) / np.maximum(Wm.sum(1), 1))
        print(
            f"   |g| median {np.median(np.abs(g)[Wm.sum(1) > 0]):.3f}; rms resid median {np.median(ra[Wm.sum(1) > 0]):.3f} max {ra.max():.3f}; worst ants {np.argsort(-ra)[:8].tolist()}"
        )
        # baselines with low |Vm| relative to median
        iu = np.triu_indices(nant, 1)
        amp = A[iu]
        good = ok[iu]
        print(
            f"   |Vavg| median {np.median(amp[good]):.3f} p5 {np.percentile(amp[good], 5):.3f} p1 {np.percentile(amp[good], 1):.3f}; per-chan mean |V| median {np.median(np.abs(v)[w > 0]):.3f}"
        )
        np.save(f"V{scan}.npy", Vm)
        np.save(f"W{scan}.npy", Wm)
