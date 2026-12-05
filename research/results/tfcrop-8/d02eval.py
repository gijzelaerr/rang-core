import sys

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, lib8d as L, cand as C

one = np.ones(256, bool)
for arm, m in (("line", 1), ("p1", 1), ("p7", 7)):
    G = L.groups(sys.argv[1], arm)
    for sg in ("kept", "mad0", "mad", "diff", "mean0"):
        for k in (
            ((2, 3, 3), (2, 3, 3, 3, 3))
            if arm != "line"
            else ((1, 1, 1), (1, 1, 1, 1, 1))
        ):
            tot = [
                L.wrong(
                    a,
                    fl,
                    C.template(
                        a.mean(axis=(0, 1)),
                        one,
                        [(m, d) for d in k],
                        mask="cum",
                        sigma=sg,
                        sm="none" if arm == "line" else "each",
                    ),
                )
                for _, a, fl in G
            ]
            print(arm, k, sg, sum(tot), tot, flush=True)
