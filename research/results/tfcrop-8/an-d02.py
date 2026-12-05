import sys

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, lib8d as L, cand as C

x = np.arange(256.0)
for arm, deg, sm in (("line", 1, False), ("p1", 3, True)):
    for name, a, fl in L.groups("d02", arm):
        A = a.mean(axis=(0, 1))
        one = np.ones(256, bool)
        Fm = (
            C.template(A, one, [(1, 1)] * 3, sm="none")
            if arm == "line"
            else C.template(A, one, [(1, 2), (1, 3), (1, 3)], mask="cum")
        )
        Km = C.template.lastmask
        wm = L.wrong(a, fl, Fm)
        best = None
        res = []
        for k in range(0, 120):
            for drop_pos_to in (k,):
                K = x >= k
                F = np.polyval(np.polyfit(x[K], A[K], deg), x)
                if sm:
                    F = C.smooth(F)
                w = L.wrong(a, fl, F)
                res.append((w, k))
        res.sort()
        # also: the model's cascade kept sets per fit count
        cas = []
        w_ = one.copy()
        for s in range(6):
            P = np.polyval(np.polyfit(x[w_], A[w_], deg), x)
            F = C.smooth(P) if sm else P
            r = A - F
            sd = np.sqrt(np.mean(r[w_] ** 2))
            cas.append(
                (s + 1, int((~w_).sum()), L.wrong(a, fl, F), round(float(sd), 5))
            )
            w_ = w_ & (r <= 2 * sd)
        print(
            f"{arm} {name:10s} model wrong {wm:6d} excl {int((~Km).sum()):3d} | best low-block k: {res[:3]} | cascade (fits, excluded, wrong, sd): {cas}"
        )
