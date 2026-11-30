import sys

import numpy as np
from rang.core_ms import open_table

ms = sys.argv[1]
ref = int(sys.argv[2]) if len(sys.argv) > 2 else 21
t = open_table(ms)
f = t.getcol("FIELD_ID")
sel = np.flatnonzero(f == 2)
a1 = t.getcol("ANTENNA1")[sel]
a2 = t.getcol("ANTENNA2")[sel]
s = t.getcol("SCAN_NUMBER")[sel]
d = t.getcol("DATA")[sel]
fl = t.getcol("FLAG")[sel]
tm = t.getcol("TIME")[sel]
freq = open_table(ms + "/SPECTRAL_WINDOW").getcol("CHAN_FREQ")[0]
df = freq[1] - freq[0]
nch = len(freq)
out = {}
for scan in (3, 5):
    res = []
    for ant in range(63):
        if ant == ref:
            continue
        r = (s == scan) & (((a1 == ref) & (a2 == ant)) | ((a1 == ant) & (a2 == ref)))
        v = np.where(fl[r][..., 0], 0, d[r][..., 0])
        v = np.where((a1[r] == ant)[:, None], v.conj(), v)  # orient ref-ant
        spec = v.sum(0)
        n = 8 * nch
        lag = np.fft.fftshift(np.abs(np.fft.fft(spec, n)))
        k = np.argmax(lag) - n // 2
        tau = k / (n * df) * 1e9
        coh = np.abs(spec.sum()) / max(np.abs(spec).sum(), 1e-30)
        # per-time delay
        taus = []
        for tt in np.unique(tm[r]):
            q = tm[r] == tt
            sp = v[q].sum(0)
            kk = (
                np.argmax(
                    np.abs(np.fft.fft(sp, n))
                    if False
                    else np.fft.fftshift(np.abs(np.fft.fft(sp, n)))
                )
                - n // 2
            )
            taus.append(kk / (n * df) * 1e9)
        res.append((ant, tau, coh, np.ptp(taus), (~fl[r][..., 0]).mean()))
    out[scan] = {a: (tau, coh, sp, fr) for a, tau, coh, sp, fr in res}
print("ant  tau3(ns) coh3 spread3 unfl3 | tau5 coh5 spread5 unfl5")
for a in sorted(out[3]):
    x, y = out[3][a], out[5][a]
    print(
        f"{a:3d} {x[0]:8.2f} {x[1]:.3f} {x[2]:6.2f} {x[3]:.2f} | {y[0]:8.2f} {y[1]:.3f} {y[2]:6.2f} {y[3]:.2f}"
    )
