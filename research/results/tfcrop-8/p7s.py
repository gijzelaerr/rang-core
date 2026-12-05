# p7 search (8.5; found from d05): mask from a stiffer cascade (pieces p, first degree d0, then d, k fits, smoothing), then a 7-piece cubic fit
import sys, itertools

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, lib8d as L, cand as C

x = np.arange(256.0)
items = [(n + ":" + g, a, fl) for n in ("d05", "d03") for g, a, fl in L.groups(n, "p7")]
res = []
for p, d0, d, sm in itertools.product((1, 2, 3, 4), (1, 2), (1, 2, 3), (True, False)):
    tot = np.zeros(6, int)
    per = []
    for g, a, fl in items:
        A = a.mean(axis=(0, 1))
        w = np.ones(256, bool)
        row = []
        for k in range(6):
            dd = d0 if k == 0 else d
            Pp = (
                np.polyval(np.polyfit(x[w], A[w], dd), x)
                if p == 1
                else C.pieces(A, w, p, dd)
            )
            F1 = C.smooth(Pp) if sm else Pp
            r = A - F1
            sd = float(np.sqrt(np.mean(r[w] ** 2)))
            w = w & (r <= 2 * sd)
            row.append(L.wrong(a, fl, C.smooth(C.pieces(A, w, 7, 3))))
        tot += row
        per.append(row)
    for k in range(6):
        res.append(
            (int(tot[k]), (p, d0, d, sm, k + 1), sum(1 for r in per if r[k] <= 10))
        )
    print(p, d0, d, sm, tot.tolist(), flush=True)
res.sort()
print("best", res[:10], "of", len(items), "groups")
