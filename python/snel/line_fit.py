# SPDX-License-Identifier: MIT
"""The arithmetic of the line steps, with no I/O: channel selections, the
per-row polynomial continuum fit (L7, #206) and the Doppler regrid (L6,
#204). `snel.line` reads and writes the Measurement Set around them.

Clean-room from the CASA documentation (casadocs `uvcontsub`, CASA 6.5.2+;
`mstransform` regridms) and CARACal 1.2.2's configuration keys; no code
read from either."""

import re

import numpy as np

_UNITS = {"hz": 1.0, "khz": 1e3, "mhz": 1e6, "ghz": 1e9}


def channel_selection(text, freq_hz):
    """A boolean mask over the channels of `freq_hz` from a CASA-style
    selection: ranges separated by `;` or `,`, each `a~b` (inclusive) or
    one value, in channels (`100~200`) or frequencies with a unit
    (`1.40~1.41GHz`, `1419.8~1421.3MHz`); an optional leading `0:` (the
    spectral window, which must be 0 or `*`) is accepted. Empty or None
    selects every channel."""
    freq = np.asarray(freq_hz, float)
    nchan = freq.size
    if text is None or not str(text).strip():
        return np.ones(nchan, bool)
    text = str(text).strip()
    if ":" in text:
        spw, text = text.split(":", 1)
        if spw.strip() not in ("0", "*", ""):
            raise ValueError(f"selection {spw}: only spectral window 0 is supported")
    keep = np.zeros(nchan, bool)
    for part in re.split(r"[;,]", text):
        part = part.strip()
        if not part:
            continue
        m = re.fullmatch(
            r"([0-9.eE+-]+)\s*(?:~\s*([0-9.eE+-]+))?\s*([kKmMgG]?[hH][zZ])?", part
        )
        if m is None:
            raise ValueError(f"cannot read the channel selection {part!r}")
        lo = float(m.group(1))
        hi = float(m.group(2)) if m.group(2) else lo
        if lo > hi:
            lo, hi = hi, lo
        if m.group(3):
            scale = _UNITS[m.group(3).lower()]
            lo, hi = lo * scale, hi * scale
            keep |= (freq >= lo) & (freq <= hi)
        else:
            if lo != int(lo) or hi != int(hi):
                raise ValueError(f"{part!r}: channels are integers (or give a unit)")
            if lo < 0 or hi >= nchan:
                raise ValueError(f"{part!r}: channels run from 0 to {nchan - 1}")
            keep[int(lo) : int(hi) + 1] = True
    return keep


def _basis(freq_hz, order):
    """The polynomial basis over the channels, on x in [-1, 1] (the
    conditioning of the normal equations does not depend on the band)."""
    freq = np.asarray(freq_hz, float)
    lo, hi = float(freq.min()), float(freq.max())
    half = (hi - lo) / 2 or 1.0
    x = (freq - (lo + hi) / 2) / half
    return np.vander(x, order + 1, increasing=True)  # (nchan, order + 1)


def fit_continuum(data, weight, flag, fit_channels, freq_hz, order=1):
    """Fit, per row and correlation, a polynomial of `order` in frequency to
    the real and imaginary parts of `data` (rows, nchan, ncorr) by weighted
    least squares over the unflagged `fit_channels`, the weights `weight`
    (same shape, or (rows, ncorr), WEIGHT broadcast). Returns
    (continuum, fitted): the continuum evaluated on every channel
    (complex128) and a (rows, ncorr) mask of the fits that had at least
    `order + 1` channels with non-zero weight (the others are not fitted:
    their continuum is 0)."""
    data = np.asarray(data)
    w = np.asarray(weight, float)
    if w.ndim == 2:
        w = np.broadcast_to(w[:, None, :], data.shape)
    w = np.where(
        np.asarray(flag, bool) | ~np.asarray(fit_channels, bool)[None, :, None], 0.0, w
    )
    w = np.where(np.isfinite(w) & (w > 0), w, 0.0)
    v = _basis(freq_hz, order)  # (nchan, k)
    k = v.shape[1]
    y = np.where(w > 0, data, 0).astype(np.complex128)
    # Normal equations per (row, corr): A = V^T W V, b = V^T W y.
    a = np.einsum("ck,rcp,cl->rpkl", v, w, v, optimize=True)
    b = np.einsum("ck,rcp->rpk", v, w * y, optimize=True)
    fitted = (w > 0).sum(axis=1) >= k
    eye = np.eye(k)
    a = np.where(fitted[..., None, None], a, eye)
    b = np.where(fitted[..., None], b, 0)
    coeffs = np.linalg.solve(a, b[..., None])[..., 0]  # (rows, ncorr, k)
    continuum = np.einsum("ck,rpk->rcp", v, coeffs, optimize=True)
    return continuum, fitted


def subtract_continuum(data, weight, flag, fit_channels, freq_hz, order=1):
    """`fit_continuum`, then (residual, flag): residual = data − continuum
    in `data`'s dtype; the flags of rows and correlations that could not be
    fitted are set on every channel (their data are left as they are)."""
    continuum, fitted = fit_continuum(data, weight, flag, fit_channels, freq_hz, order)
    data = np.asarray(data)
    residual = (data - continuum).astype(data.dtype)
    residual = np.where(fitted[:, None, :], residual, data)
    flag = np.asarray(flag, bool) | ~fitted[:, None, :]
    return residual, flag


# -- the Doppler regrid (L6, #204) -------------------------------------------------


def _ascending(freq_hz):
    """(sorted frequencies, the input channel of each sorted position)."""
    freq = np.asarray(freq_hz, float)
    order = np.argsort(freq, kind="stable")
    return freq[order], order


def _unique_factors(factor):
    """`(unique_k, inverse_or_None)` when repeated positive finite Doppler
    factors can be evaluated once and indexed back."""
    k = np.asarray(factor, float)
    if k.ndim != 1 or k.size <= 1 or not np.isfinite(k).all() or np.any(k == 0):
        return k, None
    if (k == k[0]).all():
        return k[:1], np.zeros(k.size, np.intp)
    uk, inv = np.unique(k, return_inverse=True)
    if uk.size == k.size:
        return k, None
    return uk, inv.ravel()


def nearest_picks(freq_in_hz, width_in_hz, factor, freq_out_hz):
    """For each row (`factor`: f_out_frame / f_topo per row) and output
    channel centre `freq_out_hz`, the input channel whose frame frequency is
    nearest, and whether the centre falls inside the input band (each input
    channel's own half width beyond its centre at either end). Returns
    (picks, inside), both (rows, nout)."""
    fs, order = _ascending(freq_in_hz)
    half = np.abs(np.asarray(width_in_hz, float))[order] / 2
    uk, inv = _unique_factors(factor)
    k = uk[:, None]
    # |f_i k - F| is least where |f_i - F/k| is: search in the input frame.
    p = np.asarray(freq_out_hz, float)[None, :] / k
    hi = np.clip(np.searchsorted(fs, p), 1, fs.size - 1) if fs.size > 1 else None
    if hi is None:
        idx = np.zeros(p.shape, int)
    else:
        lo = hi - 1
        idx = np.where(np.abs(fs[hi] - p) < np.abs(p - fs[lo]), hi, lo)
    picks = order[idx]
    inside = (p >= fs[0] - half[0]) & (p <= fs[-1] + half[-1])
    if inv is not None:
        return picks[inv], inside[inv]
    return picks, inside


def linear_picks(freq_in_hz, factor, freq_out_hz):
    """For each row and output channel: the two input channels around the
    centre in the row's frame, the weight t of the second (value = (1 - t)
    x_a + t x_b) and whether the centre lies between the first and last
    input channel centres. Returns (a, b, t, inside), each (rows, nout)."""
    fs, order = _ascending(freq_in_hz)
    if fs.size < 2:
        raise ValueError("linear interpolation needs two input channels or more")
    uk, inv = _unique_factors(factor)
    k = uk[:, None]
    p = np.asarray(freq_out_hz, float)[None, :] / k
    hi = np.clip(np.searchsorted(fs, p, side="right"), 1, fs.size - 1)
    lo = hi - 1
    t = (p - fs[lo]) / (fs[hi] - fs[lo])
    inside = (p >= fs[0]) & (p <= fs[-1])
    t = np.where(inside, t, 0.0)
    a, b = order[lo], order[hi]
    if inv is not None:
        return a[inv], b[inv], t[inv], inside[inv]
    return a, b, t, inside


def take_channels(values, picks):
    """values (rows, nchan, ncorr) at picks (rows, nout) or (1, nout):
    (rows, nout, ncorr)."""
    v = np.asarray(values)
    p = np.asarray(picks)
    if p.ndim == 1:
        return np.take(v, p, axis=1)
    if p.shape[0] == 1:
        return np.take(v, p[0], axis=1)
    return np.take_along_axis(v, p[:, :, None], axis=1)


def regrid_nearest(values, picks, inside, fill):
    """Nearest regrid of one column: the picked input channel, `fill`
    outside the input band."""
    out = take_channels(values, picks)
    return np.where(inside[:, :, None], out, np.asarray(fill, out.dtype))


def regrid_linear(values, a, b, t, inside):
    """Linear regrid of a data column (complex or float): (1 - t) x_a + t
    x_b, in float64 and cast back; 0 outside the input centres."""
    values = np.asarray(values)
    ta = t[:, :, None]
    out = (1 - ta) * take_channels(values, a) + ta * take_channels(values, b)
    return np.where(inside[:, :, None], out, 0).astype(values.dtype)


def regrid_linear_flag(flag, a, b, t, inside):
    """FLAG after a linear regrid: the OR of the inputs that contribute
    (weight above 0), and every channel outside the input centres."""
    ta = t[:, :, None]
    fa = take_channels(flag, a) & (ta < 1)
    fb = take_channels(flag, b) & (ta > 0)
    return fa | fb | ~inside[:, :, None]


def regrid_linear_weight(weight, a, b, t, inside):
    """WEIGHT_SPECTRUM after a linear regrid, `line regrid --weights
    propagated`: the inverse of the propagated variance (1 - t)^2 / w_a +
    t^2 / w_b; 0 where a contributing weight is 0 and outside the input
    centres. Not CASA's rule (`regrid_linear_weight_casa`)."""
    ta = t[:, :, None]
    wa = take_channels(weight, a).astype(float)
    wb = take_channels(weight, b).astype(float)
    with np.errstate(divide="ignore", invalid="ignore"):
        var = np.where(ta < 1, (1 - ta) ** 2 / wa, 0) + np.where(ta > 0, ta**2 / wb, 0)
        out = np.where(np.isfinite(var) & (var > 0), 1 / var, 0.0)
    bad = ((ta < 1) & (wa <= 0)) | ((ta > 0) & (wb <= 0))
    out = np.where(bad | ~inside[:, :, None], 0.0, out)
    return out.astype(np.asarray(weight).dtype)


def regrid_linear_weight_casa(weight, a, b, t, inside):
    """WEIGHT_SPECTRUM after a linear regrid as CASA 6.7 mstransform writes
    it (read at gate L-1, research/l1-line-gate.md section 4): the weights
    interpolated as the data are, (1 - t) w_a + t w_b, zero weights included;
    0 outside the input centres. The caller scales by the width ratio
    (`width_ratio`)."""
    ta = t[:, :, None]
    weight = np.asarray(weight)
    wa = take_channels(weight, a).astype(float)
    wb = take_channels(weight, b).astype(float)
    out = (1 - ta) * wa + ta * wb
    return np.where(inside[:, :, None], out, 0.0)


def width_ratio(width_out_hz, width_in_hz, factor, a, b=None, t=None):
    """The factor CASA 6.7 mstransform puts on WEIGHT_SPECTRUM when it
    regrids without averaging: output channel width over the input channel
    width in the output frame (|CHAN_WIDTH| x the row's factor), per row
    and output channel, (rows, nout). For a linear regrid the input width is
    interpolated between channels a and b as the data are."""
    wout = np.abs(np.asarray(width_out_hz, float))[None, :]
    win = np.abs(np.asarray(width_in_hz, float))
    w = win[a] if b is None else (1 - t) * win[a] + t * win[b]
    return wout / (w * np.asarray(factor, float)[:, None])
