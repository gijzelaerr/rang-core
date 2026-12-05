# full cascade table (r, mask, sd and wrong cells per fit) for stop-rule search (8.5; found from d05). exec'd by n1s.py, or run as v25.py BATCH ARM
import pickle, sys

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, cand as C
from rang import tfcrop

x = np.arange(256.0)


def table(items, arm, m):
    degs = [1] * 7 if arm == "line" else [2] + [3] * 6
    tab = []
    for i, (a, fl) in enumerate(items):
        A = a.mean(axis=tuple(range(a.ndim - 1)))
        w = np.ones(256, bool)
        wr = []
        sds = []
        R = []
        W = []
        for d in degs:
            Pp = (
                np.polyval(np.polyfit(x[w], A[w], d), x)
                if m == 1
                else C.pieces(A, w, m, d)
            )
            F = Pp if arm == "line" else C.smooth(Pp)
            r = A - F
            sd = float(np.sqrt(np.mean(r[w] ** 2)))
            sds.append(sd)
            R.append(r.astype(np.float32))
            W.append(w.copy())
            u = (a / F - 1).reshape(-1, 256)
            g = tfcrop.row_flags(u, np.ones(u.shape, bool), 3.0).reshape(a.shape)
            wr.append(int((g != fl).sum()))
            w = w & (r <= 2 * sd)
        tab.append(
            dict(
                i=i,
                V=bool(A.min() < 0.15 * np.median(A)),
                wr=wr,
                sd=sds,
                r=np.array(R),
                w=np.array(W),
                A=A.astype(np.float32),
            )
        )
    return tab


if "P" in globals():
    pickle.dump(table(P, arm, m), open(f"tab2-N1-{arm}.pkl", "wb"))
    print("saved N1", arm)
elif __name__ == "__main__":
    import lib8d as L

    b, arm = sys.argv[1], sys.argv[2]
    m = 7 if arm == "p7" else 1
    items = [(a, fl) for _, a, fl in L.groups(b, arm)]
    pickle.dump(table(items, arm, m), open(f"tab2-{b}-{arm}.pkl", "wb"))
    print("saved", b, arm)
