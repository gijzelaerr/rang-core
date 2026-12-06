# p7 with piece edges over the kept channels (8.5; found from d05): cascade (2,3,3,3,3) scored per fit count
import sys

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, lib8d as L, cand as C

x = np.arange(256.0)


def pieces_kept(y, w, p, deg, ov=1, evalmode="span"):
    n = len(y)
    k = np.flatnonzero(w)
    nk = len(k)
    e = C.edges(nk, p)
    out = np.empty(n)
    for j in range(p):
        lo, hi = e[j], e[j + 1]
        idx = k[lo : min(nk, hi + ov)]
        c = np.polyfit(x[idx], y[idx], min(deg, len(idx) - 1))
        a0 = 0 if j == 0 else k[lo]
        a1 = n if j == p - 1 else k[hi]
        out[a0:a1] = np.polyval(c, x[a0:a1])
    return out


tot = {}
for name in sys.argv[1:]:
    for g, a, fl in L.groups(name, "p7"):
        A = a.mean(axis=(0, 1))
        w = np.ones(256, bool)
        wr = []
        for d in (2, 3, 3, 3, 3):
            F = C.smooth(pieces_kept(A, w, 7, d))
            r = A - F
            sd = float(np.sqrt(np.mean(r[w] ** 2)))
            wr.append(L.wrong(a, fl, F))
            w = w & (r <= 2 * sd)
        for i, v in enumerate(wr):
            tot[(name, i)] = tot.get((name, i), 0) + v
        print(name, f"{g:24s}", wr, flush=True)
print("totals per fit count", tot)
