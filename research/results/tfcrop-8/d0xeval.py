import sys

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, lib8d as L, cand as C

one = np.ones(256, bool)
for arm, m in (("line", 1), ("p1", 1)):
    G = L.groups(sys.argv[1], arm)
    first = 1 if arm == "line" else 2
    base = 1 if arm == "line" else 3
    for c in (2.0, 2.2, 2.5, 2.8, 3.0):
        for n in (3, 5, 10):
            tot = [
                L.wrong(
                    a,
                    fl,
                    C.template(
                        a.mean(axis=(0, 1)),
                        one,
                        [(m, first)] + [(m, base)] * (n - 1),
                        mask="cum",
                        clip=c,
                        sm="none" if arm == "line" else "each",
                    ),
                )
                for _, a, fl in G
            ]
            print(sys.argv[1], arm, "clip", c, "n", n, sum(tot), tot, flush=True)
