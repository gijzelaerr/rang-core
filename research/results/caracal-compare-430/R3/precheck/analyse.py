# R3 pre-check analysis (caracal-compare-430, 2026-12-18). Read-only on the run root.
# Per m000 baseline and step (input, flag_spw, static mask, AOFlagger): flagged share (any
# correlation, as tfcrop's extendpols), share of integrations over 80 % and over 70 %.
# Then the growfreq-80 extension model of the R2 diag (k-crosscal-diag3.py), per scan:
# integrations over 80 % flagged whole, then channels over 50 % of the scan flagged whole
# (growtime 50, ntime='scan'). No tfcrop flags of its own and no round-0 calflag: a lower
# bound on what enters K1. K1 (solint 60s, refant m000) loses an antenna in an interval
# when its m000 baseline keeps no unflagged sample there.
# R2 replay: compares the replayed AOFlagger flags with K's saved mypipelinerun_flag_after.
# usage: python analyse.py RUN_ROOT R2_CAL_MS OUT_JSON
import json
import sys

import casacore.tables as T
import numpy as np

rr, r2cal, out = sys.argv[1:4]
STEPS = ["0input", "1spw", "2mask", "3aoflagger"]


def load(c, field):
    ms = f"{rr}/{c}.ms"
    t = T.table(ms, ack=False)
    shape = (t.nrows(),) + t.getcell("FLAG", 0).shape
    names = list(T.table(ms + "/ANTENNA", ack=False).getcol("NAME"))
    pos = T.table(ms + "/ANTENNA", ack=False).getcol("POSITION")
    fid = list(T.table(ms + "/FIELD", ack=False).getcol("NAME")).index(field)
    sel = np.where(t.getcol("FIELD_ID") == fid)[0]
    a1, a2 = t.getcol("ANTENNA1")[sel], t.getcol("ANTENNA2")[sel]
    a0 = names.index("m000")
    oth = np.where(a1 == a0, a2, a1)
    meta = {
        "names": names,
        "d0": np.linalg.norm(pos - pos[a0], axis=1),
        "oth": oth,
        "time": t.getcol("TIME")[sel],
        "scan": t.getcol("SCAN_NUMBER")[sel],
        "sel": sel,
        "shape": shape,
    }
    snaps = {}
    for s in STEPS:
        b = np.load(f"{rr}/snap-{c}-{s}.npy")
        f = np.unpackbits(b, count=int(np.prod(shape))).reshape(shape).astype(bool)
        snaps[s] = f[sel]
    return meta, snaps


def extend(F, m):
    E = F.copy()
    E[E.mean(axis=1) > 0.8] = True
    for o in np.unique(m["oth"]):
        for s in np.unique(m["scan"]):
            k = np.where((m["oth"] == o) & (m["scan"] == s))[0]
            if len(k):
                E[k[:, None], np.where(E[k].mean(axis=0) > 0.5)[0][None, :]] = True
    return E


def per_bl(F, m):
    rs = F.mean(axis=1)
    r = {}
    for o in np.unique(m["oth"]):
        k = m["oth"] == o
        r[m["names"][o]] = [
            round(float(rs[k].mean()), 3),
            round(float((rs[k] > 0.8).mean()), 3),
            round(float((rs[k] > 0.7).mean()), 3),
        ]
    return r


def k1(E, m):
    alive = ~E.all(axis=1)
    iv = np.zeros(len(E), int)
    for s in np.unique(m["scan"]):
        k = m["scan"] == s
        iv[k] = s * 1000 + ((m["time"][k] - m["time"][k].min()) // 60).astype(int)
    ivs = np.unique(iv)
    r = {}
    for o in np.unique(m["oth"]):
        k = m["oth"] == o
        lost = [bool(not alive[k & (iv == i)].any()) for i in ivs]
        r[m["names"][o]] = [int(sum(lost)), len(ivs)]
    return r


res = {}
for c, field in (("r2", "J1939-6342"), ("r3", "J0408-6545")):
    m, S = load(c, field)
    F = {s: S[s].any(axis=2) for s in STEPS}
    E = extend(F["3aoflagger"], m)
    kk = k1(E, m)
    lost_all = sorted(a for a, (n, t) in kk.items() if n == t)
    lost_some = sorted(a for a, (n, t) in kk.items() if 0 < n < t)
    d = {
        "field": field,
        "rows": len(m["sel"]),
        "scans": sorted(int(s) for s in np.unique(m["scan"])),
        "dist_m000_m": {
            m["names"][o]: round(float(m["d0"][o]), 1) for o in np.unique(m["oth"])
        },
        "steps": {s: per_bl(F[s], m) for s in STEPS},
        "extend80_model": per_bl(E, m),
        "k1_intervals_lost": kk,
        "k1_lost_all_intervals": lost_all,
        "k1_lost_some_intervals": lost_some,
        "total": {s: round(float(F[s].mean()), 4) for s in STEPS}
        | {"extend80": round(float(E.mean()), 4)},
    }
    if c == "r2":
        rows = np.load(f"{rr}/r2_rows.npy")[m["sel"]]
        v = T.table(r2cal + ".flagversions/flags.mypipelinerun_flag_after", ack=False)
        lo, hi = rows[0], rows[-1] + 1
        fa = v.getcol("FLAG", startrow=lo, nrow=hi - lo)[rows - lo]
        rep = S["3aoflagger"]
        d["replay_vs_flag_after"] = {
            "samples": int(fa.size),
            "equal_share": float((fa == rep).mean()),
            "replay_only": int((rep & ~fa).sum()),
            "saved_only": int((fa & ~rep).sum()),
            "saved_per_bl": per_bl(fa.any(axis=2), m),
        }
        print(
            "r2 replay vs saved flag_after:",
            d["replay_vs_flag_after"]["equal_share"],
            "replay-only",
            d["replay_vs_flag_after"]["replay_only"],
            "saved-only",
            d["replay_vs_flag_after"]["saved_only"],
            flush=True,
        )
    res[c] = d
    print(f"== {c} {field} rows {d['rows']} scans {d['scans']} totals {d['total']}")
    print(
        "ant dist | input | spw | mask | aoflagger [share, >80%, >70%] | extend80 | K1 intervals lost"
    )
    for o in sorted(d["dist_m000_m"], key=lambda a: d["dist_m000_m"][a]):
        print(
            " ",
            o,
            d["dist_m000_m"][o],
            *(d["steps"][s][o] for s in STEPS),
            d["extend80_model"][o],
            d["k1_intervals_lost"][o],
        )
    near = [a for a, x in d["dist_m000_m"].items() if x < 1000]
    print(
        f"{c}: lost in all K1 intervals {len(lost_all)} (within 1 km of m000: {len(near)});"
        f" lost in some {len(lost_some)}: {lost_some}",
        flush=True,
    )
with open(out, "w") as fh:
    json.dump(res, fh)
