import sys

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, lib8d as L, cand as C

one = np.ones(256, bool)
for arm, m in (("line", 1), ("p1", 1), ("p7", 7)):
    G = L.groups(sys.argv[1], arm)
    base = 1 if arm == "line" else 3
    first = 1 if arm == "line" else 2
    for n in (3, 4, 5, 7, 10):
        tot = [
            L.wrong(
                a,
                fl,
                C.template(
                    a.mean(axis=(0, 1)),
                    one,
                    [(m, first)] + [(m, base)] * (n - 1),
                    mask="fresh",
                    sm="none" if arm == "line" else "each",
                ),
            )
            for _, a, fl in G
        ]
        print(arm, "fresh", n, sum(tot), tot, flush=True)
