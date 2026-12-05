# score d05 (8.4): per group and arm, cascade wrong cells at fit counts 1..7, CASA's implied end block L, dip groups with the dip kept
import sys, re

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, lib8d as L, cand as C

x = np.arange(256.0)


def fit(A, K, arm, m):
    if arm == "line":
        return np.polyval(np.polyfit(x[K], A[K], 1), x)
    return C.smooth(
        np.polyval(np.polyfit(x[K], A[K], 3), x) if m == 1 else C.pieces(A, K, m, 3)
    )


for arm, m in (("line", 1), ("p1", 1), ("p7", 7)):
    degs = [1] * 7 if arm == "line" else [2] + [3] * 6
    for g, a, fl in L.groups("d05", arm):
        A = a[0].mean(0)
        w = np.ones(256, bool)
        wr = []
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
            wr.append(L.wrong(a, fl, F))
            nex.append(int((~w[:128]).sum()))
            w = w & (r <= 2 * sd)
        out = f"{arm} {g:24s} casc {wr} nexLow {nex}"
        if arm != "p7":
            res = [L.wrong(a, fl, fit(A, x >= Lb, arm, m)) for Lb in range(0, 120)]
            b = int(np.argmin(res))
            out += f" | block L {b} wr {res[b]}"
            mm = re.search(r"dip.*-c(\d+)", g)
            if mm:
                c0 = int(mm.group(1))
                res2 = [
                    L.wrong(
                        a, fl, fit(A, (x >= Lb) | (x == c0) | (x == c0 + 1), arm, m)
                    )
                    for Lb in range(0, 120)
                ]
                b2 = int(np.argmin(res2))
                out += f" | dip kept: L {b2} wr {res2[b2]}"
            mm = re.search(r"adj.*-c(\d+)", g)
            if mm:
                c0 = int(mm.group(1))
                res2 = [
                    L.wrong(
                        a, fl, fit(A, (x >= Lb) & (x != c0) & (x != c0 + 1), arm, m)
                    )
                    for Lb in range(0, 120)
                ]
                b2 = int(np.argmin(res2))
                out += f" | probe excluded: L {b2} wr {res2[b2]}"
        print(out, flush=True)
