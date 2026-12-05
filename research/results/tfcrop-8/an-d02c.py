import sys

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, lib8d as L, cand as C

np.set_printoptions(precision=3, linewidth=250, suppress=True)
one = np.ones(256, bool)
for arm in ("p7", "p1", "line"):
    for name, a, fl in L.groups("d02", arm)[:4]:
        A = a.mean(axis=(0, 1))
        B = 2 * np.ones(256)
        Fm = (
            C.template(A, one, [(1, 1)] * 3, sm="none")
            if arm == "line"
            else C.template(
                A, one, [(7 if arm == "p7" else 1, d) for d in (2, 3, 3)], mask="cum"
            )
        )
        Fc, lo, hi, bad = L.ro.invert(a, fl, 3.0, F0=Fm)
        ok = np.isfinite(lo) & np.isfinite(hi)
        print(arm, name, "crossed", bad, "finite", int(ok.sum()))
        print("   A/2-1   ", (A / 2 - 1)[0:80:4])
        print("   casa/2-1", np.where(ok, Fc / 2 - 1, np.nan)[0:80:4])
        print("   model   ", (Fm / 2 - 1)[0:80:4])
        print(
            "   casa tail",
            np.where(ok, Fc / 2 - 1, np.nan)[176:256:8],
            " model tail",
            (Fm / 2 - 1)[176:256:8],
        )
