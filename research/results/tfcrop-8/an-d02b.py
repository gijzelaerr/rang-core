import sys

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, lib8d as L, cand as C

x = np.arange(256.0)


def cascade(A, degs, sm):
    w = np.ones(256, bool)
    out = []
    for d in degs:
        P = np.polyval(np.polyfit(x[w], A[w], d), x)
        F = C.smooth(P) if sm else P
        r = A - F
        sd = float(np.sqrt(np.mean(r[w] ** 2)))
        out.append((F, sd, int((~w).sum())))
        w = w & (r <= 2 * sd)
    return out


for arm, degs, sm in (
    ("line", [1] * 8, False),
    ("p1", [2] + [3] * 7, True),
    ("p7", None, True),
):
    if arm == "p7":
        continue
    for name, a, fl in L.groups("d02", arm):
        A = a.mean(axis=(0, 1))
        cs = cascade(A, degs, sm)
        wr = [L.wrong(a, fl, F) for F, _, _ in cs]
        sds = np.array([s for _, s, _ in cs])
        print(
            f"{arm} {name:10s} wrong/fit {wr} ratio {np.round(sds[1:] / sds[:-1], 3).tolist()} excl {[e for _, _, e in cs]}"
        )
