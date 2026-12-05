# per plane cascade table: wrong cells and sd per fit count (line arm or poly [2,3,3,...])
import pickle

x = np.arange(256.0)
degs = [1] * 7 if arm == "line" else [2] + [3] * 6
tab = []
for i, (a, fl) in enumerate(P):
    A = a.mean(0)
    w = np.ones(256, bool)
    wr = []
    sds = []
    nex = []
    for d in degs:
        Pp = (
            np.polyval(np.polyfit(x[w], A[w], d), x) if m == 1 else C.pieces(A, w, m, d)
        )
        F = Pp if arm == "line" else C.smooth(Pp)
        r = A - F
        sd = float(np.sqrt(np.mean(r[w] ** 2)))
        sds.append(sd)
        nex.append(int((~w).sum()))
        u = a / F[None] - 1
        g = tfcrop.row_flags(u, np.ones(u.shape, bool), 3.0)
        wr.append(int((g != fl).sum()))
        w = w & (r <= 2 * sd)
    tab.append(
        dict(
            am=float(A.mean()),
            med=float(np.median(A)),
            i=i,
            V=bool(A.min() < 0.15 * np.median(A)),
            wr=wr,
            sd=sds,
            nex=nex,
            nc=int(fl.sum()),
        )
    )
pickle.dump(tab, open(f"tab-N1-{arm}.pkl", "wb"))
print("saved", len(tab))
