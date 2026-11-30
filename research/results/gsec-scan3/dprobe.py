import numpy as np
from casacore import tables as ct

D = "/home/gijs/rang-data/outputs/uhf-gate-20261126/D/1752418159.ms"
t = ct.table(D, ack=False, readonly=True, lockoptions="autonoread")
q = t.query(
    "FIELD_ID==2 && SCAN_NUMBER in [3,5] && (ANTENNA1==21 || ANTENNA2==21)",
    columns="ROWID() as R, ANTENNA1, ANTENNA2, SCAN_NUMBER, TIME, DATA",
)
rid = q.getcol("R")
a1 = q.getcol("ANTENNA1")
a2 = q.getcol("ANTENNA2")
sc = q.getcol("SCAN_NUMBER")
tm = q.getcol("TIME")
want = [5, 12, 44, 45, 49, 51, 52, 54, 61]
keep = np.isin(np.where(a1 == 21, a2, a1), want)
rid, a1, a2, sc, tm = rid[keep], a1[keep], a2[keep], sc[keep], tm[keep]
data = np.array([t.getcell("DATA", int(r)) for r in rid])
flags = {}
for v in ("rang_flag_20261127T155237Z", "rang_calibrate_20261127T170456Z"):
    fv = ct.table(D + ".flagversions/flags." + v, ack=False)
    flags[v] = np.array([fv.getcell("FLAG", int(r)) for r in rid])
    fv.close()
freq = ct.table(D + "/SPECTRAL_WINDOW", ack=False).getcol("CHAN_FREQ")[0]
df = freq[1] - freq[0]
print(
    "rows",
    len(rid),
    "chans",
    data.shape,
    "scans 3/5 times",
    [np.unique(tm[sc == s]).size for s in (3, 5)],
)
for v, fl in flags.items():
    print("== flags", v)
    for ant in want:
        line = f"ant {ant:2d}"
        for s in (3, 5):
            r = (sc == s) & ((a1 == ant) | (a2 == ant))
            x = np.where(fl[r][..., 0], 0, data[r][..., 0])
            x = np.where((a1[r] == ant)[:, None], x.conj(), x)
            spec = x.sum(0)
            n = 4 * len(spec)
            lag = np.fft.fftshift(np.abs(np.fft.fft(spec, n)))
            k = np.argmax(lag) - n // 2
            coh = np.abs(spec.sum()) / max(np.abs(spec).sum(), 1e-30)
            # per-dump delay
            taus = []
            for tt in np.unique(tm[r]):
                sp = x[tm[r] == tt].sum(0)
                kk = np.argmax(np.fft.fftshift(np.abs(np.fft.fft(sp, n)))) - n // 2
                taus.append(round(kk / (n * df) * 1e9, 1))
            line += f" | s{s} tau {k / (n * df) * 1e9:7.1f} ns coh {coh:.3f} unfl {(~fl[r][..., 0]).mean():.2f} per-dump {taus}"
        print(line)
