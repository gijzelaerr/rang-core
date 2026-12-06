# p7: masks from one-piece cascades of k fits, then one or more 7-piece fits (8.5; found from d05)
import sys

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, lib8d as L, cand as C

x = np.arange(256.0)
G = {g: (a, fl) for g, a, fl in L.groups("d05", "p7")}
for g in sys.argv[1:]:
    a, fl = G[g]
    A = a.mean(axis=(0, 1))
    w = np.ones(256, bool)
    for k, d in enumerate([2, 3, 3, 3, 3, 3]):
        F1 = C.smooth(np.polyval(np.polyfit(x[w], A[w], d), x))
        r = A - F1
        sd = float(np.sqrt(np.mean(r[w] ** 2)))
        w = w & (r <= 2 * sd)
        F = C.smooth(C.pieces(A, w, 7, 3))
        w2 = w & (A - F <= 2 * np.sqrt(np.mean((A - F)[w] ** 2)))
        F2 = C.smooth(C.pieces(A, w2, 7, 3))
        print(
            g,
            "1p fits",
            k + 1,
            "excluded",
            np.flatnonzero(~w).tolist(),
            "-> p7 once",
            L.wrong(a, fl, F),
            "twice",
            L.wrong(a, fl, F2),
            flush=True,
        )
