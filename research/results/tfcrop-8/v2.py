one = lambda A: np.ones(len(A), bool)
fn = (
    (lambda A: C.template(A, one(A), [(1, 1)] * 3, sm="none"))
    if arm == "line"
    else (lambda A: C.template(A, one(A), [(m, x) for x in (2, 3, 3)], mask="cum"))
)
ratios = []
chans = []
perplane = []
for i, (a, fl) in enumerate(P):
    A = a.mean(axis=0)
    F = fn(A)
    u = a / F[None] - 1
    g, sd = tfcrop.row_flags(u, np.ones(u.shape, bool), 3.0, return_sd=True)
    d = g != fl
    if d.any():
        r = np.abs(u[d]) / (3.0 * sd.repeat(u.shape[1], 1)[d])
        ratios += list(r)
        chans += list(np.nonzero(d)[1])
        perplane.append((i, int(d.sum()), int((g & ~fl).sum()), int((fl & ~g).sum())))
ratios = np.array(ratios)
print(arm, "wrong", len(ratios), "planes", len(perplane))
print(" |ratio-1| quantiles", np.quantile(np.abs(ratios - 1), [0.1, 0.5, 0.9, 0.99]))
print(" channel hist (16 bins)", np.histogram(chans, bins=16, range=(0, 256))[0])
perplane.sort(key=lambda t: -t[1])
print(" worst planes (idx, wrong, extra, missed)", perplane[:12])
