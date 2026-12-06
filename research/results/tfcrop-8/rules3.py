# stop rules on full cascade tables (8.5; found from d05): stop at fit k when the largest kept residual r/sd <= T (or the newly excluded count is 0)
import pickle, sys
import numpy as np

arm = sys.argv[1]
sets = {s: pickle.load(open(f"tab2-{s}-{arm}.pkl", "rb")) for s in sys.argv[2:]}


def q(t, k, two=False):
    r = t["r"][k]
    w = t["w"][k]
    s = t["sd"][k]
    return float(((np.abs(r) if two else r)[w]).max() / s)


def choose(t, rule):
    kind, T, kmin, kmax = rule[:4]
    for k in range(kmin - 1, kmax):
        if kind == "maxr" and q(t, k) <= T:
            return k
        if kind == "maxabs" and q(t, k, True) <= T:
            return k
    return kmax - 1


res = []
for kind in ("maxr", "maxabs"):
    for T in np.arange(2.0, 8.01, 0.25):
        for kmin in (1, 2, 3):
            for kmax in (5, 6, 7):
                r = (kind, round(float(T), 2), kmin, kmax)
                row = {
                    s: (
                        sum(t["wr"][choose(t, r)] for t in tab if not t["V"]),
                        sum(t["wr"][choose(t, r)] for t in tab if t["V"]),
                    )
                    for s, tab in sets.items()
                }
                res.append((sum(a for a, b in row.values()), r, row))
res.sort(key=lambda z: z[0])
for z in res[:12]:
    print(arm, z)
for k in (3, 4, 5, 6):
    print(
        arm,
        "fixed",
        k,
        {s: sum(t["wr"][k - 1] for t in tab if not t["V"]) for s, tab in sets.items()},
    )
# per-fit q quantiles where each fit count is CASA's best (diagnostic)
for s, tab in sets.items():
    for k in range(2, 7):
        qs = [
            q(t, k - 1)
            for t in tab
            if not t["V"]
            and int(np.argmin(t["wr"])) == k - 1
            and t["wr"][k - 1] < t["wr"][k - 2]
        ]
        qn = [
            q(t, k - 1) for t in tab if not t["V"] and int(np.argmin(t["wr"])) > k - 1
        ]
        if qs or qn:
            print(
                arm,
                s,
                "fit",
                k,
                "q at best fit (5/50/95%)",
                np.round(np.quantile(qs, [0.05, 0.5, 0.95]), 2) if qs else "-",
                "q where CASA went on",
                np.round(np.quantile(qn, [0.05, 0.5, 0.95]), 2) if qn else "-",
                len(qs),
                len(qn),
            )
