one = lambda A: np.ones(len(A), bool)
x = np.arange(256.0)
res = []
for i, (a, fl) in enumerate(P):
    A = a.mean(0)
    if A.min() >= 0.15 * np.median(A):
        continue
    F = C.template(A, one(A), [(1, 2), (1, 3), (1, 3)], mask="cum")
    K = C.template.lastmask
    u = a / F[None] - 1
    g = tfcrop.row_flags(u, np.ones(u.shape, bool), 3.0)
    w0 = int((g != fl).sum())
    if w0 < 20:
        continue
    best = (w0, None)
    for L in (1, 2, 3, 4, 6, 8, 12, 16, 24, 32, 48, 64):
        for lo in range(0, 257 - L, max(1, L // 4)):
            for val in (True, False):
                K2 = K.copy()
                K2[lo : lo + L] = val
                if (K2 == K).all() or K2.sum() < 4:
                    continue
                F2 = C.smooth(np.polyval(np.polyfit(x[K2], A[K2], 3), x))
                u = a / F2[None] - 1
                g = tfcrop.row_flags(u, np.ones(u.shape, bool), 3.0)
                w = int((g != fl).sum())
                if w < best[0]:
                    best = (w, (lo, L, val))
    print(
        i,
        "model wrong",
        w0,
        "kept",
        int(K.sum()),
        "excluded runs",
        np.flatnonzero(np.diff(np.r_[1, K.astype(int), 1]) != 0)[:10],
        "best block",
        best,
        flush=True,
    )
