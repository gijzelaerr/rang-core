# Candidate band-template rules (research/v8d-tfcrop.md section 3) and scorer
import sys, pickle, itertools

sys.path.insert(0, "C:/Users/gijsm/Worktrees/rang/tfcrop-8/python")
import numpy as np
from rang import tfcrop as _tf


def smooth(y, hw=2):
    y = np.array(y, float)
    n = len(y)
    w = 2 * hw + 1
    for f in range(hw, n - hw):
        y[f] = y[f - hw : f + hw + 1].sum() / w
    return y


def edges(n, p):
    w = n // p
    off = (n - p * w) // 2
    return [0] + [off + k * w for k in range(1, p)] + [n]


def lsq(x, y, w, deg):
    k = int(w.sum())
    if k == 0:
        return np.zeros(len(x))
    return np.polyval(np.polyfit(x[w], y[w], min(deg, k - 1)), x)


def pieces(y, w, p, deg, ov=1):
    n = len(y)
    x = np.arange(n, dtype=float)
    out = np.empty(n)
    if p == 1:
        return lsq(x, y, w, deg)
    e = edges(n, p)
    for lo, hi in itertools.pairwise(e):
        h = min(n, hi + ov)
        out[lo:hi] = lsq(x[lo:h], y[lo:h], w[lo:h], deg)[: hi - lo]
    return out


def template(
    A,
    valid,
    sched,
    clip=2.0,
    mask="fresh",
    sm="each",
    sigma="kept",
    resid="F",
    stop=None,
    ov=1,
    twosided=False,
    negclip=None,
    inner=1,
    lagsd=False,
    minfit=0,
    stopabs=False,
    keepprev=False,
    repl=None,
    hyst=None,
):
    """sched: list of (pieces, degree[, clip])."""
    n = len(A)
    w = valid.copy()
    F = np.zeros(n)
    prev = None
    prev2 = None
    Y = np.array(A, float)
    for s, st in enumerate(sched):
        p, deg = st[0], st[1]
        c = st[2] if len(st) > 2 else clip
        Fprev = F
        if repl is None:
            P = pieces(A, w, p, deg, ov)
        else:
            P = pieces(Y, valid, p, deg, ov)
        last = s == len(sched) - 1
        F = smooth(P) if (sm == "each" or (sm == "last" and last)) else P
        G = F if resid == "F" else P
        r = A - G
        sel = valid if sigma == "all" else w
        if not sel.any():
            break
        rs = r[sel]
        if sigma in ("kept", "all"):
            sd = float(np.sqrt(np.mean(rs**2)))
        elif sigma == "mad0":
            sd = 1.4826 * float(np.median(np.abs(rs)))
        elif sigma == "mad":
            sd = 1.4826 * float(np.median(np.abs(rs - np.median(rs))))
        elif sigma == "std":
            sd = float(np.std(rs))
        elif sigma == "diff":
            sd = float(np.std(np.diff(rs)) / np.sqrt(2))
        elif sigma == "mean0":
            sd = float(np.mean(np.abs(rs))) * 1.2533
        if (
            stop is not None
            and prev is not None
            and s >= minfit
            and abs(sd - prev) < (stop if stopabs else stop * prev)
        ):
            if keepprev:
                F = Fprev
            break
        prev = sd
        if last:
            template.lastmask = w.copy()
            break
        sdl = prev2 if (lagsd and prev2 is not None) else sd
        prev2 = sd
        keep = (np.abs(r) if twosided else r) <= c * sdl
        for _ in range(inner - 1):
            kk = (w if mask == "cum" else valid) & keep
            if not kk.any():
                break
            sd2 = float(np.sqrt(np.mean(r[kk] ** 2)))
            keep = (np.abs(r) if twosided else r) <= c * sd2
        if negclip is not None:
            keep &= r >= -negclip * sd
        if hyst is not None:
            ex = ~keep
            while True:
                nb = np.zeros(n, bool)
                nb[1:] |= ex[:-1]
                nb[:-1] |= ex[1:]
                add = nb & ~ex & (r > hyst * sd)
                if not add.any():
                    break
                ex |= add
            keep = ~ex
        w = (w & keep) if mask == "cum" else (valid & keep)
        if repl == "fit":
            Y = np.where(w, A, G)
        elif repl == "fitcum":
            Y = np.where(w, Y, G)
        elif repl == "fitthr":
            Y = np.where(w, A, G + c * sd)
    if sm == "last" and False:
        pass
    return F


def load(*names):
    items = []
    for nm in names:
        items += pickle.load(
            open(f"D:/rang/outputs/tfcrop-8-20261205/corpus-{nm}.pkl", "rb")
        )
    return items


def wrong(it, F, cut=3.0):
    a = it["a"].astype(np.float64)
    fl = (
        np.unpackbits(it["fl"])[: int(np.prod(it["shape"]))]
        .astype(bool)
        .reshape(it["shape"])
    )
    u = (a / F[None, None] - 1).reshape(-1, a.shape[2])
    got = _tf.row_flags(u, np.ones(u.shape, bool), cut).reshape(a.shape)
    return int((got != fl).sum())


def outside(it, F, tol=0.0):
    lo, hi = it["lo"], it["hi"]
    ok = lo <= hi
    return int(((F < lo - tol * np.abs(F)) | (F > hi + tol * np.abs(F)))[ok].sum())


def score(items, rule, cells=True, verbose=False):
    tot_w = tot_o = 0
    per = {}
    for it in items:
        F = rule(it)
        o = outside(it, F)
        wv = wrong(it, F) if cells else 0
        per[it["name"]] = (wv, o)
        tot_w += wv
        tot_o += o
    return tot_w, tot_o, per
