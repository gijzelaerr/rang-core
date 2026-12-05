one = lambda A: np.ones(len(A), bool)
x = np.arange(256.0)
rows = []
for i, (a, fl) in enumerate(P):
    A = a.mean(0)
    if A.min() < 0.15 * np.median(A):
        continue
    F = C.template(A, one(A), [(1, 1)] * 3, sm="none")
    K = C.template.lastmask
    u = a / F[None] - 1
    g = tfcrop.row_flags(u, np.ones(u.shape, bool), 3.0)
    w0 = int((g != fl).sum())
    if w0 >= 40:
        rows.append((i, w0, K))
for i, w0, K in rows[:14]:
    a, fl = P[i]
    A = a.mean(0)
    best = (w0, None)
    ties = 0
    for L in (1, 2, 3, 4, 6, 8, 12, 16, 24, 32):
        for lo in range(0, 257 - L):
            for val in (True, False):
                K2 = K.copy()
                K2[lo : lo + L] = val
                if (K2 == K).all():
                    continue
                F2 = np.polyval(np.polyfit(x[K2], A[K2], 1), x)
                u = a / F2[None] - 1
                g = tfcrop.row_flags(u, np.ones(u.shape, bool), 3.0)
                w = int((g != fl).sum())
                if w < best[0]:
                    best = (w, (lo, L, val))
                    ties = 0
                elif w == best[0]:
                    ties += 1
    ex = np.flatnonzero(~K)
    print(
        i,
        "model wrong",
        w0,
        "excluded",
        len(ex),
        "first/last excl",
        ex[:3],
        ex[-3:],
        "best",
        best,
        "ties",
        ties,
        flush=True,
    )
