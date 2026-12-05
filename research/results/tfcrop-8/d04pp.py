# d04 rescored per plane (each plane has its own noisy average; tab-d02.py averaged over the group's planes)
import sys, pickle

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, lib8d as L, cand as C

x = np.arange(256.0)
name = sys.argv[1] if len(sys.argv) > 1 else "d04"
for arm, m in (("line", 1), ("p1", 1), ("p7", 7)):
    degs = [1] * 7 if arm == "line" else [2] + [3] * 6
    for gname, a, fl in L.groups(name, arm):
        tot = np.zeros(len(degs), int)
        best = []
        for p in range(a.shape[0]):
            A = a[p].mean(0)
            w = np.ones(256, bool)
            wr = []
            for d in degs:
                Pp = (
                    np.polyval(np.polyfit(x[w], A[w], d), x)
                    if m == 1
                    else C.pieces(A, w, m, d)
                )
                F = Pp if arm == "line" else C.smooth(Pp)
                r = A - F
                sd = float(np.sqrt(np.mean(r[w] ** 2)))
                wr.append(L.wrong(a[p : p + 1], fl[p : p + 1], F))
                w = w & (r <= 2 * sd)
            tot += wr
            best.append(int(np.argmin(wr)) + 1)
        print(
            name,
            arm,
            gname,
            "planes",
            a.shape[0],
            "wrong per fit count",
            tot.tolist(),
            "best count per plane (hist 1..7)",
            np.bincount(best, minlength=8)[1:].tolist(),
            flush=True,
        )
