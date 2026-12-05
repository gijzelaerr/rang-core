# CASA's implied end block per group (kept = channels >= L, one final fit), and r/sigma at the boundary under that fit
import sys

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, lib8d as L, cand as C

x = np.arange(256.0)


def fit(A, K, arm):
    if arm == "line":
        return np.polyval(np.polyfit(x[K], A[K], 1), x)
    return C.smooth(np.polyval(np.polyfit(x[K], A[K], 3), x))


for name in sys.argv[1:]:
    for arm in ("line", "p1"):
        for gname, a, fl in L.groups(name, arm):
            A = a.mean(axis=(0, 1))
            res = []
            for Lb in range(0, 140):
                K = x >= Lb
                F = fit(A, K, arm)
                res.append(L.wrong(a, fl, F))
            res = np.array(res)
            b = int(res.argmin())
            ties = np.flatnonzero(res <= res.min() + 0)
            K = x >= b
            F = fit(A, K, arm)
            r = A - F
            sd = float(np.sqrt(np.mean(r[K] ** 2)))
            q = [
                round(float(r[i] / sd), 2)
                for i in range(max(0, b - 3), min(256, b + 3))
            ]
            print(
                name,
                arm,
                gname,
                "best L",
                b,
                "wrong",
                int(res.min()),
                "ties",
                ties.min(),
                ties.max(),
                "wrong at L=0",
                int(res[0]),
                "r/sd at L-3..L+2",
                q,
                flush=True,
            )
