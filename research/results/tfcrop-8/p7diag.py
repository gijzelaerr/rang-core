# p7 diagnosis on one steep group (8.5; found from d05)
import sys

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, lib8d as L, cand as C

x = np.arange(256.0)
G = {g: (a, fl) for g, a, fl in L.groups(sys.argv[1], "p7")}
a, fl = G[sys.argv[2]]
A = a.mean(axis=(0, 1))
w = np.ones(256, bool)
for k, d in enumerate([2, 3, 3, 3, 3]):
    F = C.smooth(C.pieces(A, w, 7, d))
    r = A - F
    sd = float(np.sqrt(np.mean(r[w] ** 2)))
    print(
        "fit",
        k + 1,
        "deg",
        d,
        "wrong",
        L.wrong(a, fl, F),
        "sd",
        round(sd, 5),
        "excluded",
        np.flatnonzero(~w).tolist(),
    )
    print("   r/sd 0..20", np.round(r[:21] / sd, 2).tolist())
    w = w & (r <= 2 * sd)
for Lb in (11, 12, 13, 14):
    F = C.smooth(C.pieces(A, x >= Lb, 7, 3))
    print("block", Lb, L.wrong(a, fl, F))
