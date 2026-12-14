# SPDX-License-Identifier: MIT
"""The arithmetic of the line steps, with no I/O: channel selections, the
per-row polynomial continuum fit (L7, #206) and the Doppler regrid (L6,
#204). `rang.line` reads and writes the Measurement Set around them.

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
