one = lambda A: np.ones(len(A), bool)
fn = (
    (lambda A: C.template(A, one(A), [(1, 1)] * 3, sm="none"))
    if arm == "line"
    else (lambda A: C.template(A, one(A), [(m, x) for x in (2, 3, 3)], mask="cum"))
)
VP = [(a, fl) for a, fl in P if a.mean(0).min() < 0.15 * np.median(a.mean(0))]
neg = pos = 0
wn = wp = 0
for a, fl in VP:
    A = a.mean(0)
    F = fn(A)
    u = a / F[None] - 1
    g = tfcrop.row_flags(u, np.ones(u.shape, bool), 3.0)
    d = g != fl
    negc = np.broadcast_to(F[None] <= 0, d.shape)
    wn += int((d & negc).sum())
    wp += int((d & ~negc).sum())
    neg += int(negc.sum())
print(
    arm,
    "V planes",
    len(VP),
    "wrong where F<=0:",
    wn,
    "of",
    neg,
    "cells with F<=0; wrong where F>0:",
    wp,
)
for lab, tr in (
    ("u=0 where F<=0", lambda a, F: np.where(F[None] > 0, a / F[None] - 1, 0.0)),
    ("abs F", lambda a, F: a / np.abs(F)[None] - 1),
    ("u=-1+..flag where F<=0 (live False)", None),
):
    wr = tp = ng = nc = 0
    for a, fl in VP:
        A = a.mean(0)
        F = fn(A)
        if tr is None:
            u = np.where(F[None] > 0, a / F[None] - 1, 0.0)
            live = np.broadcast_to(F[None] > 0, a.shape)
        else:
            u = tr(a, F)
            live = np.ones(a.shape, bool)
        g = tfcrop.row_flags(u, live, 3.0)
        wr += int((g != fl).sum())
        tp += int((g & fl).sum())
        ng += int(g.sum())
        nc += int(fl.sum())
    print(f"  {lab:40s} wrong {wr} P {tp / max(ng, 1):.3f} R {tp / max(nc, 1):.3f}")
