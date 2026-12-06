import sys

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, lib8d as L, cand as C

one = np.ones(256, bool)
for arm, m in (("line", 1), ("p1", 1)):
    G = L.groups(sys.argv[1], arm)
    first = 1 if arm == "line" else 2
    base = 1 if arm == "line" else 3
    for hy in (None, 0.5, 1.0, 1.5):
        for n in (3, 4):
            tot = [
                L.wrong(
                    a,
                    fl,
                    C.template(
                        a.mean(axis=(0, 1)),
                        one,
                        [(m, first)] + [(m, base)] * (n - 1),
                        mask="cum",
                        hyst=hy,
                        sm="none" if arm == "line" else "each",
                    ),
                )
                for _, a, fl in G
            ]
            print(sys.argv[1], arm, "hyst", hy, "n", n, sum(tot), tot, flush=True)
