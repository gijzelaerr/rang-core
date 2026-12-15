#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Issue #91: the smoother of research/bandpass-smooth-91.md section 2, kept
here as research code (outcome 2: not merged into rang.cal_bandpass).
`smooth_gains(gains, flags, kind)` on `(ntime, nchan, nant, 2)` arrays."""

import numpy as np

SMOOTH_KINDS = ("poly", "median")
SMOOTH_DEGREE = 12
SMOOTH_WINDOW = 5


def _smooth_row(values, ok, kind, degree, window):
    """One (interval, antenna, hand) row: the smoothed amplitude and
    unwrapped phase on the unflagged channels `ok`, evaluated on every
    channel from the first to the last of them (None when too few)."""
    idx = np.flatnonzero(ok)
    if kind == "poly" and idx.size < degree + 1 or idx.size < 2:
        return None
    lo, hi = idx[0], idx[-1]
    amp = np.abs(values[idx]).astype(float)
    phase = np.unwrap(np.angle(values[idx]).astype(float))
    span = np.arange(lo, hi + 1)
    if kind == "poly":
        x = (idx - lo) / max(hi - lo, 1) * 2.0 - 1.0
        xs = (span - lo) / max(hi - lo, 1) * 2.0 - 1.0
        leg = np.polynomial.legendre
        a = leg.legval(xs, leg.legfit(x, amp, degree))
        p = leg.legval(xs, leg.legfit(x, phase, degree))
    else:
        half = window // 2
        a_k = np.array([np.median(amp[np.abs(idx - c) <= half]) for c in idx])
        p_k = np.array([np.median(phase[np.abs(idx - c) <= half]) for c in idx])
        a = np.interp(span, idx, a_k)
        p = np.interp(span, idx, p_k)
    return lo, hi, a * np.exp(1j * p)


def smooth_gains(gains, flags, kind, degree=SMOOTH_DEGREE, window=SMOOTH_WINDOW):
    """Issue #91 (research/bandpass-smooth-91.md): B `smooth` on
    `(ntime, nchan, nant, 2)` gains and flags. `poly`: Legendre fits of the
    amplitude and the unwrapped phase in channel (degree `degree`, as CASA's
    BPOLY without its weights); `median`: running medians over `window`
    channels. Every channel from the first to the last unflagged one of a row
    gets the smoothed value and is unflagged; the others are unchanged.
    Returns new `(gains, flags)`."""
    if kind not in SMOOTH_KINDS:
        raise ValueError(f"bandpass smooth must be one of {SMOOTH_KINDS}, not {kind!r}")
    if int(degree) < 0 or int(window) < 1:
        raise ValueError("bandpass smooth: degree >= 0 and window >= 1")
    gains, flags = gains.copy(), flags.copy()
    ntime, _, nant, nhand = gains.shape
    for t in range(ntime):
        for a in range(nant):
            for h in range(nhand):
                ok = ~flags[t, :, a, h] & np.isfinite(gains[t, :, a, h])
                got = _smooth_row(gains[t, :, a, h], ok, kind, int(degree), int(window))
                if got is None:
                    continue
                lo, hi, v = got
                gains[t, lo : hi + 1, a, h] = v.astype(gains.dtype)
                flags[t, lo : hi + 1, a, h] = False
    return gains, flags
