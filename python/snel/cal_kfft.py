# SPDX-License-Identifier: MIT
"""CASA's K estimator (issue #100, research/uhf-3b-diag.md section 1;
`calibrate` K terms with `estimator: casa`): per interval, delay bin, hand
and antenna, the peak of the 8x zero-padded FFT of the visibility spectrum
on the antenna's baseline to the reference antenna, refined by a parabola,
with no Gauss-Newton step and no offset.

Written from CASA's documented behaviour (research/c2b-delay.md section 1)
and checked against CASA 6.7.6.14 `gaincal(gaintype='K')` as a black box
(tests/test_k_casa_fft_100.py, research/k-casa-fft-100.md); no CASA code
is copied. The data are divided by the model per cell and the weight
multiplied by |M|^2 (a cell with model 0 keeps its datum and weight); per
channel `S = sum w V / sum w` over the interval's unflagged rows of the
baseline (conjugated where the reference antenna is the first); `S` padded
to `8 nchan` points; `tau_a - tau_ref` from the peak, positive where the
phase of `V_(a, ref)` rises with frequency."""

from __future__ import annotations

import numpy as np

PAD = 8


def fft_peak_delay(s: np.ndarray, df: float) -> float:
    """The delay (s) of the peak of |FFT| of `s` zero-padded to `PAD *
    len(s)` points, refined by a parabola through the peak and its
    neighbours (not at the edges), in centred order: the first maximum."""
    nchan = len(s)
    n = PAD * nchan
    spec = np.fft.fft(np.asarray(s, np.complex128), n)
    amp = np.abs(np.fft.fftshift(spec))  # index i holds frequency i - n/2
    ipk = int(np.argmax(amp))
    fipk = float(ipk)
    if 0 < ipk < n - 1:
        a0, a1, a2 = amp[ipk - 1], amp[ipk], amp[ipk + 1]
        den = a0 - 2.0 * a1 + a2
        if den != 0.0:
            fipk = ipk + 0.5 - (a2 - a1) / den
    return (fipk - n // 2) / n / df


def delay_error(s: np.ndarray, sumw: np.ndarray, freq: np.ndarray) -> float:
    """snelkat's error (s) of the delay of `s` (CASA writes none): the weighted
    least-squares slope error of the channel phases, var(arg S) = 1 / (W
    |S|^2), W the channel's summed weight."""
    w = sumw * np.abs(s) ** 2
    total = w.sum()
    if total <= 0:
        return 0.0
    mean = (w * freq).sum() / total
    s2 = (w * (freq - mean) ** 2).sum()
    return 0.0 if s2 <= 0 else 1.0 / (2 * np.pi * np.sqrt(s2))


def solve(
    data, model, weights, cells, a1, a2, tb, fb, freq, nant, refant, ntime, nfreq
):
    """Delays (s) `(ntime, nfreq, nant, 2)`, flags (antenna without an
    unflagged baseline to `refant` in the interval and bin; the refant is
    unflagged at 0 when it has data) and errors (s). `cells` (row, chan)
    True where the cell is flagged (`cal_delay._cell_flags`); `data`,
    `model`, `weights` `(row, chan, 4)`, hands 0 and 3."""
    delays = np.zeros((ntime, nfreq, nant, 2))
    err = np.zeros((ntime, nfreq, nant, 2))
    flags = np.ones((ntime, nfreq, nant, 2), bool)
    a1 = np.asarray(a1, np.int64)
    a2 = np.asarray(a2, np.int64)
    tb = np.asarray(tb, np.int64)
    on_ref = ((a1 == refant) | (a2 == refant)) & (a1 != a2)
    for f in range(nfreq):
        chans = np.flatnonzero(np.asarray(fb) == f)
        if len(chans) == 0:
            continue
        fr = np.asarray(freq, np.float64)[chans]
        df = fr[1] - fr[0] if len(fr) > 1 else 1.0
        for t in range(ntime):
            rows = np.flatnonzero(on_ref & (tb == t))
            if not len(rows):
                continue
            other = np.where(a1[rows] == refant, a2[rows], a1[rows])
            # V_(a, ref): conjugate the rows whose first antenna is the refant
            flip = a1[rows] == refant
            for h, c in enumerate((0, 3)):
                v = data[rows][:, chans, c].astype(np.complex128)
                m = model[rows][:, chans, c].astype(np.complex128)
                w = weights[rows][:, chans, c].astype(np.float64)
                w = np.where(cells[rows][:, chans], 0.0, w)
                nz = m != 0
                v = np.where(nz, v / np.where(nz, m, 1), v)
                w = np.where(nz, w * np.abs(m) ** 2, w)
                v = np.where(flip[:, None], np.conj(v), v)
                for a in np.unique(other):
                    sel = other == a
                    sw = w[sel].sum(0)
                    if not (sw > 0).any():
                        continue
                    s = np.where(
                        sw > 0, (w[sel] * v[sel]).sum(0) / np.where(sw > 0, sw, 1), 0
                    )
                    delays[t, f, a, h] = fft_peak_delay(s, df)
                    err[t, f, a, h] = delay_error(s, sw, fr)
                    flags[t, f, a, h] = False
                if not flags[t, f, :, h].all():
                    flags[t, f, refant, h] = False
    return delays, flags, err
