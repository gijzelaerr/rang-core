# SPDX-License-Identifier: MIT
"""CASA's `flagdata(mode='tfcrop')` (research/v8-tfcrop.md; V8b's first
attempt in research/v8b-flagdata.md, section 9.3).

Per (chunk, baseline, correlation) time-frequency plane of the selected
values (amplitudes for `ABS`), as casadocs 6.7 describes tfcrop: average the
unflagged values along one axis, fit a robust line or piecewise polynomial
to the average ("the base of RFI spikes"), divide it out, and flag the
points whose relative deviation exceeds the cutoff times the per-row
standard deviation; then the other axis. No CASA source was read: every
choice the documentation leaves open is set from CASA's output on probe MSs
and is named in section 7 of the note (D1, D2, ...).

`plane` is the NumPy reference; `flag_chunk` runs it over a chunk, or the
Rust kernel `rang._core.tfcrop` when `TF["kernel"] == "rust"`.
"""

from __future__ import annotations

import itertools

import numpy as np

# tfcrop is not at parity with CASA (research/v8-tfcrop.md, section 5):
# rang.tasks.flagdata refuses mode='tfcrop' unless this is set True (the
# probe and gate harnesses do; nothing else should).
ENABLED = False

TF = {
    "kernel": "numpy",
    # D2: the robust line is a least-squares line refitted LINE_FITS - 1
    # times to the points whose residual is at most FIT_CLIP times the rms
    # residual (one-sided: points above the fit are left out).
    "line_fits": 3,
    "fit_clip": 2.0,
    # The piecewise polynomial (V8d 8.1): the degree of each fit.
    "poly_degrees": (2, 3, 3),
    "window_min_live": 2,
    "piece_min": 2,
    "piece_scope": "pass",
    # D1: per-row passes stop when the sd changes by less than this
    # (absolute; the previous sd starts at 0); at most `passes`.
    "row_tol": 0.1,
    "passes": 5,
}


def _lsq(x, y, w, deg):
    n = int(w.sum())
    if n == 0:
        return np.zeros_like(y)
    deg = min(deg, n - 1)
    co = np.polyfit(x[w], y[w], deg)
    return np.polyval(co, x)


def _piece_edges(n, npieces):
    """V8c c05: pieces of floor(n / npieces) channels, the remainder split
    floor/ceil between the first and the last piece."""
    w = n // npieces
    off = (n - npieces * w) // 2
    return [0] + [off + k * w for k in range(1, npieces)] + [n]


def _pieces(y, w, npieces, deg):
    """Independent least-squares polynomials per piece; each piece's fit
    also uses the first channel of the next piece (V8c c06, c10)."""
    n = len(y)
    x = np.arange(n, dtype=np.float64)
    if npieces <= 1:
        return _lsq(x, y, w, deg)
    out = np.empty(n)
    for lo, hi in itertools.pairwise(_piece_edges(n, npieces)):
        top = min(n, hi + 1)
        out[lo:hi] = _lsq(x[lo:top], y[lo:top], w[lo:top], deg)[: hi - lo]
    return out


def _smooth(y):
    """V8c c02, c06: in-place 5-point running mean over channels 2..n-3 in
    increasing order (smoothed values enter later windows); the two
    channels at each end keep the fit."""
    y = np.array(y, dtype=np.float64)
    for f in range(2, len(y) - 2):
        y[f] = y[f - 2 : f + 3].sum() / 5.0
    return y


def _schedule(kind, maxnpieces):
    """(npieces, degree) of each fit (V8 D2 for 'line'; V8d 8.1 for 'poly':
    a quadratic first fit, then two cubic fits, all at `maxnpieces`)."""
    if kind == "line":
        return [(1, 1)] * TF["line_fits"]
    m = max(1, int(maxnpieces))
    return [(m, d) for d in TF["poly_degrees"]]


def robust_fit(avg, valid, kind, maxnpieces):
    """The band template of a 1-D average `avg` over its `valid` points:
    least-squares fits per the schedule; after each fit but the last the
    points whose residual exceeds FIT_CLIP times the rms residual (about 0,
    over the points the fit used) leave the fit (one-sided: only points
    above the template). 'line' takes a fresh mask each fit (V8 D2);
    'poly' a cumulative one and the 5-point smoothing (V8d 8.1, V8c)."""
    w = valid.copy()
    fit = np.zeros_like(avg)
    sched = _schedule(kind, maxnpieces)
    for s, (p, deg) in enumerate(sched):
        fit = _pieces(avg, w, p, deg)
        if kind != "line":
            fit = _smooth(fit)
        if s == len(sched) - 1 or not w.any():
            break
        res = avg - fit
        sd = float(np.sqrt(np.mean(res[w] ** 2)))
        keep = res <= TF["fit_clip"] * sd
        w = (w & keep) if kind != "line" else (valid & keep)
    return fit


def row_flags(u, live, cut, return_sd=False):
    """D1: per row of `u` (relative deviations), sd = sqrt(mean u^2) over
    its live points; flag |u| > cut * sd; repeat on the rest, a row
    stopping when its sd changes by less than `row_tol` (absolute) from the
    previous pass, the previous value starting at 0. With `return_sd`, also
    the sd each row's last flagging pass used (D4's scale)."""
    new = np.zeros(u.shape, bool)
    done = np.zeros((u.shape[0], 1), bool)
    prev = np.zeros((u.shape[0], 1))
    used = np.zeros((u.shape[0], 1))
    for _ in range(TF["passes"]):
        ok = live & ~new
        cnt = ok.sum(axis=1, keepdims=True)
        sd = np.sqrt(np.where(ok, u * u, 0.0).sum(axis=1, keepdims=True)
                     / np.maximum(cnt, 1))  # fmt: skip
        used = np.where(done, used, sd)
        new |= ok & (np.abs(u) > cut * sd) & ~done & (cnt > 0)
        done |= np.abs(sd - prev) < TF["row_tol"]
        prev = sd
        if done.all():
            break
    return (new, used) if return_sd else new


def window_flags(u, sd, cut, mode, halfwin):
    """D4: sliding windows of 2 * halfwin + 1 points along each row, over
    every point of the row (flagged ones included), only where the whole
    window lies inside the row. 'sum' flags the centre where the mean of
    |u| over the window exceeds cut * sd; 'std' where the rms of u does;
    'both' either (the rms is never below the mean of |u|, so 'both' equals
    'std'). `sd` is each row's scale from D1."""
    n = u.shape[1]
    w = 2 * halfwin + 1
    hit = np.zeros(u.shape, bool)
    if n < w:
        return hit
    kernel = np.ones(w) / w

    def run(x):
        return np.apply_along_axis(lambda r: np.convolve(r, kernel, "valid"), 1, x)

    inner = slice(halfwin, n - halfwin)
    if mode in ("sum", "both"):
        hit[:, inner] |= run(np.abs(u)) > cut * sd
    if mode in ("std", "both"):
        hit[:, inner] |= np.sqrt(run(u * u)) > cut * sd
    return hit


def _pass(a, flag, axis, cutoff, fitkind, npieces, winstats="none", halfwin=1):
    """One direction. axis=0 is 'freq': the mean over time of the unflagged
    points of each channel (the band) is fitted across channels and the
    rows are times; axis=1 is 'time', the same with the axes exchanged."""
    if axis == 1:
        return _pass(a.T, flag.T, 0, cutoff, fitkind, npieces, winstats, halfwin).T
    live = ~flag
    cnt = live.sum(axis=0)
    avg = np.where(live, a, 0.0).sum(axis=0) / np.maximum(cnt, 1)
    fit = robust_fit(avg, cnt > 0, fitkind, npieces)
    with np.errstate(invalid="ignore", divide="ignore"):
        u = np.where(fit[None, :] != 0, a / fit[None, :] - 1.0, 0.0)
    if fitkind == "poly" and TF["piece_min"] > 0 and npieces > 1:
        # D5 (candidate): a piece with too few valid points stops the pass.
        edges = np.linspace(0, len(avg), npieces + 1).round().astype(int)
        valid = cnt > 0
        short = np.zeros(len(avg), bool)
        for lo, hi in itertools.pairwise(edges):
            if int(valid[lo:hi].sum()) < TF["piece_min"]:
                short[lo:hi] = True
        if short.any() and TF["piece_scope"] == "pass":
            return np.zeros(a.shape, bool)
        if short.any():
            live = live & ~short[None, :]
    new, sd = row_flags(u, live, cutoff, return_sd=True)
    if winstats not in ("none", None, ""):
        # D4b: a flagged point enters the windows as u = -1 (its value as 0).
        rows_ok = live.sum(axis=1, keepdims=True) >= TF["window_min_live"]
        new |= (
            window_flags(np.where(live, u, -1.0), sd, cutoff, winstats, halfwin)
            & live
            & rows_ok
        )
    return new


def plane(a, flag, params):
    """New flags of one (time, channel) plane `a` with existing `flag`."""
    ws = params.get("usewindowstats", "none") or "none"
    hw = int(params.get("halfwin", 1))
    dims = params.get("flagdimension", "freqtime")
    order = {"freq": ("freq",), "time": ("time",), "freqtime": ("freq", "time"),
             "timefreq": ("time", "freq")}[dims]  # fmt: skip
    new = np.zeros_like(flag)
    for d in order:
        if d == "freq":
            new |= _pass(a, flag | new, 0, float(params.get("freqcutoff", 3.0)),
                         params.get("freqfit", "poly"), int(params.get("maxnpieces", 7)), ws, hw)  # fmt: skip
        else:
            new |= _pass(a, flag | new, 1, float(params.get("timecutoff", 4.0)),
                         params.get("timefit", "line"), int(params.get("maxnpieces", 7)), ws, hw)  # fmt: skip
    return new


def flag_chunk(values, flag, cells, a1, a2, time, chunk, params):
    """New flags (bool, like `flag`) of the rows of one batch of whole
    chunks: every (chunk, baseline) group in time order, every selected
    correlation, the selected channels."""
    out = np.zeros_like(flag)
    key = np.stack([chunk, a1, a2], axis=1)
    _, group = np.unique(key, axis=0, return_inverse=True)
    group = group.reshape(-1)
    chans = cells.any(axis=(0, 2))
    corrs = cells.any(axis=(0, 1))
    for g in range(group.max() + 1 if len(group) else 0):
        rows = np.flatnonzero(group == g)
        rows = rows[np.argsort(time[rows], kind="stable")]
        for c in np.flatnonzero(corrs):
            a = np.asarray(values[rows][:, chans, c], np.float64)
            f = flag[rows][:, chans, c] | ~np.isfinite(a)
            a = np.where(np.isfinite(a), a, 0.0)
            new = plane(a, f, params)
            sub = out[rows]
            sub[:, np.flatnonzero(chans), c] |= new
            out[rows] = sub
    return out
