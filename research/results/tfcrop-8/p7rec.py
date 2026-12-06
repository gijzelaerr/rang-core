# p7: recover CASA's kept set by greedy single-channel flips from the best end block (8.5; found from d05; noise-free groups)
import sys

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, lib8d as L, cand as C

x = np.arange(256.0)
for name in ("d05", "d03"):
    for g, a, fl in L.groups(name, "p7"):
        if g.startswith("noi"):
            continue
        A = a.mean(axis=(0, 1))
        ev = lambda K: L.wrong(a, fl, C.smooth(C.pieces(A, K, 7, 3)))
        res = [ev(x >= Lb) for Lb in range(0, 60)]
        b = int(np.argmin(res))
        K = x >= b
        cur = res[b]
        while cur > 0:
            best = (cur, None)
            for c in range(0, 80):
                K2 = K.copy()
                K2[c] = ~K2[c]
                v = ev(K2)
                if v < best[0]:
                    best = (v, c)
            if best[1] is None:
                break
            K[best[1]] = ~K[best[1]]
            cur = best[0]
        print(
            name,
            f"{g:24s}",
            "block",
            b,
            res[b],
            "-> recovered",
            cur,
            "excluded",
            np.flatnonzero(~K).tolist(),
            flush=True,
        )
