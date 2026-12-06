# p7 on steep ends (8.5; found from d05): CASA's implied end block under a final 7-piece fit, and masks from stiffer stages
import sys

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, lib8d as L, cand as C

x = np.arange(256.0)


def p7(A, K, deg=3):
    return C.smooth(C.pieces(A, K, 7, deg))


def casc(A, sched, w=None):
    w = np.ones(256, bool) if w is None else w.copy()
    for p, d in sched:
        Pp = (
            np.polyval(np.polyfit(x[w], A[w], d), x) if p == 1 else C.pieces(A, w, p, d)
        )
        F = C.smooth(Pp)
        r = A - F
        sd = float(np.sqrt(np.mean(r[w] ** 2)))
        w = w & (r <= 2 * sd)
    return w, F


for name in sys.argv[1:]:
    for g, a, fl in L.groups(name, "p7"):
        A = a.mean(axis=(0, 1))
        res = [L.wrong(a, fl, p7(A, x >= Lb)) for Lb in range(0, 60)]
        b = int(np.argmin(res))
        _, F0 = casc(A, [(7, 2), (7, 3), (7, 3)])
        out = [
            f"{name} {g:24s} ref {L.wrong(a, fl, F0)} | block L {b} wr {res[b]} (L=0 {res[0]})"
        ]
        for lab, sched in (
            ("1p q,c,c", [(1, 2), (1, 3), (1, 3)]),
            ("1p x5", [(1, 2)] + [(1, 3)] * 4),
            ("3p q,c,c", [(3, 2), (3, 3), (3, 3)]),
            ("line x4", [(1, 1)] * 4),
        ):
            w, _ = casc(A, sched)
            _, F = casc(A, [(7, 3)], w)
            out.append(f"{lab}+p7 {L.wrong(a, fl, F)}")
        print(" | ".join(out), flush=True)
