# R3 pre-check, per scan and per K1 interval (caracal-compare-430, 2026-12-19). Read-only on
# the run root; the same growfreq-80 extension model as analyse.py (no step rerun), applied to
# the AOFlagger snapshot of m000's baselines. Per scan: the K1 intervals (60 s from the scan's
# first sample) and how many of m000's baselines keep an unflagged sample in each.
# usage: python per_scan.py RUN_ROOT OUT_JSON
import json
import sys

import casacore.tables as T
import numpy as np

rr, out = sys.argv[1:3]


def extend(F, oth, scan):
    E = F.copy()
    E[E.mean(axis=1) > 0.8] = True
    for o in np.unique(oth):
        for s in np.unique(scan):
            k = np.where((oth == o) & (scan == s))[0]
            if len(k):
                E[k[:, None], np.where(E[k].mean(axis=0) > 0.5)[0][None, :]] = True
    return E


res = {}
for c, field in (("r2", "J1939-6342"), ("r3", "J0408-6545")):
    ms = f"{rr}/{c}.ms"
    t = T.table(ms, ack=False)
    shape = (t.nrows(), *t.getcell("FLAG", 0).shape)
    names = list(T.table(ms + "/ANTENNA", ack=False).getcol("NAME"))
    fid = list(T.table(ms + "/FIELD", ack=False).getcol("NAME")).index(field)
    sel = np.where(t.getcol("FIELD_ID") == fid)[0]
    a1, a2 = t.getcol("ANTENNA1")[sel], t.getcol("ANTENNA2")[sel]
    a0 = names.index("m000")
    oth = np.where(a1 == a0, a2, a1)
    time, scan = t.getcol("TIME")[sel], t.getcol("SCAN_NUMBER")[sel]
    b = np.load(f"{rr}/snap-{c}-3aoflagger.npy")
    f = np.unpackbits(b, count=int(np.prod(shape))).reshape(shape).astype(bool)[sel]
    alive = ~extend(f.any(axis=2), oth, scan).all(axis=1)
    d = {}
    for s in np.unique(scan):
        k = scan == s
        iv = ((time[k] - time[k].min()) // 60).astype(int)
        o_k, al = oth[k], alive[k]
        kept, lost = [], {}
        for i in np.unique(iv):
            ok = set(o_k[(iv == i) & al].tolist())
            kept.append(len(ok))
            for o in np.unique(o_k):
                if o not in ok:
                    lost[names[o]] = lost.get(names[o], 0) + 1
        d[int(s)] = {
            "intervals": len(kept),
            "baselines_kept_per_interval": kept,
            "lost": lost,
        }
        print(
            c, field, "scan", int(s), "intervals", len(kept), "kept", kept, flush=True
        )
        part = {a: n for a, n in lost.items() if n < len(kept)}
        print("  lost in part of the scan:", part, flush=True)
    res[c] = d
with open(out, "w") as fh:
    json.dump(res, fh)
