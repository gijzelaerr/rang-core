import sys, pickle

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, lib8d as L, cand as C

x = np.arange(256.0)
for arm, m in (("line", 1), ("p1", 1), ("p7", 7)):
    degs = [1] * 7 if arm == "line" else [2] + [3] * 6
    tab = []
    for name, a, fl in L.groups(sys.argv[1], arm):
        A = a.mean(axis=(0, 1))
        w = np.ones(256, bool)
        wr = []
        sds = []
        nex = []
        for d in degs:
            Pp = (
                np.polyval(np.polyfit(x[w], A[w], d), x)
                if m == 1
                else C.pieces(A, w, m, d)
            )
            F = Pp if arm == "line" else C.smooth(Pp)
            r = A - F
            sd = float(np.sqrt(np.mean(r[w] ** 2)))
            sds.append(sd)
            nex.append(int((~w).sum()))
            wr.append(L.wrong(a, fl, F))
            w = w & (r <= 2 * sd)
        tab.append(
            dict(
                am=float(A.mean()),
                med=float(np.median(A)),
                i=name,
                V=False,
                wr=wr,
                sd=sds,
                nex=nex,
            )
        )
    pickle.dump(tab, open(f"tab-{sys.argv[1]}-{arm}.pkl", "wb"))
