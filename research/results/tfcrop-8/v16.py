np.set_printoptions(precision=4, linewidth=250, suppress=True)
x = np.arange(256.0)
out = []
for i, (a, fl) in enumerate(P):
    A = a.mean(0)
    if A.min() < 0.15 * np.median(A):
        continue
    w = np.ones(256, bool)
    sds = []
    wr = []
    for s in range(5):
        F = np.polyval(np.polyfit(x[w], A[w], 1), x)
        r = A - F
        sd = np.sqrt(np.mean(r[w] ** 2))
        sds.append(sd)
        u = a / F[None] - 1
        g = tfcrop.row_flags(u, np.ones(u.shape, bool), 3.0)
        wr.append(int((g != fl).sum()))
        w = w & (r <= 2 * sd)
    wr = np.array(wr)
    best = [k + 1 for k in range(5) if wr[k] == wr.min()]
    out.append((i, best, wr, np.array(sds) / A.mean()))
import collections

cnt = collections.Counter(tuple(b) for _, b, _, _ in out)
print(cnt.most_common(12))
for i, b, wr, s in out[:40]:
    rel = s[1:] / s[:-1]
    print(i, b, wr, "sd/meanA", s, "ratio", rel)
