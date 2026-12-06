np.set_printoptions(precision=2, linewidth=250, suppress=True)
x = np.arange(256.0)
for i in (43, 6, 384):
    a, fl = P[i]
    A = a.mean(0)
    w = np.ones(256, bool)
    print(i)
    for s in range(4):
        F = np.polyval(np.polyfit(x[w], A[w], 1), x)
        r = A - F
        sd = np.sqrt(np.mean(r[w] ** 2))
        print(f"  fit{s + 1} kept {w.sum()} q[0:40:2]", (r / sd)[0:40:2])
        w = w & (r <= 2 * sd)
    print(
        "  A noise est (A-smooth) rms",
        np.sqrt(np.mean((A[1:-1] - 0.5 * (A[:-2] + A[2:])) ** 2) / 1.5),
        "mean A",
        A.mean(),
    )
