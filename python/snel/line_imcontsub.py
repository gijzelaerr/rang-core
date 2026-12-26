# SPDX-License-Identifier: MIT
"""Step L12 (#214): image-plane continuum subtraction of a line cube, as
CARACal 1.2.2's `imcontsub` runs contsub 1.0.5 (research/spectral-line-scope.md
section 3; gate note research/l1-line-gate.md).

Per pixel, the spectrum is fitted by weighted least squares with a B-spline
of `order` (3) whose interior knots fall every `segments` km/s, each knot
moved by a random whole number of channels up to an eighth of the knot
spacing (contsub's jitter, which keeps knots from lining up across
pixels). Channels inside the mask cube (non-zero: line) and NaNs are left
out of the fit. The continuum and the line cube (data minus continuum) are
written as FITS.

The knot rule (spacing from the channel velocity width, the jitter and the
pixel order in which the jitter is drawn) is contsub 1.0.5's
(`contsub/fitfuncs.py`, MIT License, Copyright (c) 2023 amirkazemim; notice
in THIRD-PARTY-NOTICES.txt). Two changes:
the random generator is seeded (`seed`; contsub's is not, so its output
changes from run to run), and the fit is NumPy least squares on the same
spline space as `scipy.interpolate.splrep(x, y, w, t=..., task=-1, k=3)`
instead of FITPACK, so snelkat needs no SciPy. With the same knots the two
agree to rounding; gate L-1 compares them within 1e-3 x rms with contsub
fed the same seed (local: contsub needs Python < 3.13 and Stimela).
Not ported: contsub's sigma-clip automask (a 3-D erosion) and its chained
iterations; `fit_tol` is.
"""

import contextlib
from pathlib import Path

import numpy as np

KM_S = 3e5  # contsub's speed of light in km/s

# The noise of the fitted continuum in a masked channel, over the noise of one
# channel, above which `subtract` warns (#670). It is at most 1 in the
# channels the fit uses.
NOISE_LIMIT = 1.0

# The normal equations are used up to this variance inflation (the largest
# A_kk (A^-1)_kk, whatever the scale of the functions); beyond it, a `_Projection`.
# They lose about this factor times 1e-16 of the data in the fit.
MAX_INFLATION = 1e8
MAX_SHARED = 8  # projections kept for the pixels to come


class ImContSubError(Exception):
    """Refused: the message says why."""


def knot_layout(freq_hz, segments_kms):
    """contsub's (imax, interior knot channels, jitter half-width): the
    channel velocity width dv from the two highest and the two lowest
    frequencies, imax = nchan // (segments // dv) + 1 segments, interior
    knots at linspace(0, nchan, imax)[1:-1], jitter (nchan // imax) // 8."""
    x = np.asarray(freq_hz, float)
    nchan = x.size
    if nchan < 2:
        raise ImContSubError(
            f"need at least 2 channels to measure channel velocity width (got {nchan})"
        )
    hi, lo = np.sort(x)[-2:], np.sort(x)[:2]
    dvl = abs(hi[1] - hi[0]) / hi.mean() * KM_S
    dvh = abs(lo[1] - lo[0]) / lo.mean() * KM_S
    dv = (dvl + dvh) / 2
    per = segments_kms // dv
    if per < 1:
        raise ImContSubError(
            f"segments {segments_kms} km/s is under one channel ({dv:.3f} km/s)"
        )
    imax = int(nchan / per) + 1
    interior = np.linspace(0, nchan, imax, dtype=int)[1:-1]
    return imax, interior, (nchan // imax) // 8


def bspline_basis(x, knots, order):
    """B-spline basis of `order` on the full knot vectors `knots` (P, m),
    evaluated at `x` (C,): (P, C, m - order - 1). The last interval is
    closed on the right, as FITPACK evaluates it.

    Only the order + 1 functions that are non-zero at a channel are
    computed: the recursion of `_bspline_basis_dense` on a window around the
    channel's knot interval, padded with zeros, so every value comes from
    the same operations and the array equals the dense one (#547,
    research/line-precision-547.md)."""
    x = np.asarray(x, float)
    t = np.asarray(knots, float)
    if t.ndim == 1:
        t = t[None]
    p, m = t.shape
    nb = m - order - 1
    # The interval [t_j, t_j+1) holding x: the number of knots at or below
    # x, less one (knot j is at or below channel c from searchsorted on);
    # at the last knot, the last non-empty interval.
    rows = np.arange(p)
    count = np.zeros((p, x.size + 1), np.int64)
    np.add.at(count, (np.repeat(rows, m), np.searchsorted(x, t, "left").ravel()), 1)
    mu = np.cumsum(count, axis=1)[:, : x.size] - 1
    last = np.argmax(np.where(t[:, 1:] > t[:, :-1], np.arange(m - 1), -1), axis=1)
    mu = np.where(x[None, :] == t[:, -1:], last[:, None], mu)
    xr = x[None, :, None]
    vals = np.ones(mu.shape + (1,))
    zero = np.zeros(mu.shape + (1,))
    for k in range(1, order + 1):
        # Per interval u, the window's functions j = u - k .. u: their
        # knots and the guarded denominators, on (P, m) and then gathered
        # once per channel; the same values the dense recursion uses.
        j = np.arange(m)[:, None] - k + np.arange(k + 1)
        t0, tk = t[:, np.clip(j, 0, m - 1)], t[:, np.clip(j + k, 0, m - 1)]
        t1, tk1 = t[:, np.clip(j + 1, 0, m - 1)], t[:, np.clip(j + k + 1, 0, m - 1)]
        table = np.stack([t0, tk - t0, tk1, tk1 - t1, tk > t0, tk1 > t1], axis=2)
        g = table[rows[:, None], mu]  # (P, C, 6, k + 1)
        with np.errstate(divide="ignore", invalid="ignore"):
            a = np.where(g[:, :, 4] != 0, (xr - g[:, :, 0]) / g[:, :, 1], 0.0)
            c = np.where(g[:, :, 5] != 0, (g[:, :, 2] - xr) / g[:, :, 3], 0.0)
        padded = np.concatenate([zero, vals, zero], axis=2)
        vals = a * padded[..., :-1] + c * padded[..., 1:]
    b = np.zeros((p, x.size, nb))
    idx = mu[..., None] - order + np.arange(order + 1)
    np.put_along_axis(b, idx, vals, axis=2)
    return b


def _bspline_basis_dense(x, knots, order):
    """`bspline_basis` over every knot interval (the reference: the
    computation before #547)."""
    x = np.asarray(x, float)
    t = np.asarray(knots, float)
    if t.ndim == 1:
        t = t[None]
    xr = x[None, :, None]
    left, right = t[:, None, :-1], t[:, None, 1:]
    b = ((left <= xr) & (xr < right)).astype(float)
    # x at the last knot: the last non-empty interval.
    last = np.argmax(
        np.where(t[:, 1:] > t[:, :-1], np.arange(t.shape[1] - 1), -1), axis=1
    )
    at_end = x[None, :] == t[:, -1:]
    rows, cols = np.nonzero(at_end)
    b[rows, cols, :] = 0
    b[rows, cols, last[rows]] = 1
    for k in range(1, order + 1):
        n = t.shape[1] - 1 - k
        t0, tk = t[:, None, :n], t[:, None, k : k + n]
        t1, tk1 = t[:, None, 1 : n + 1], t[:, None, k + 1 : k + 1 + n]
        with np.errstate(divide="ignore", invalid="ignore"):
            a = np.where(tk > t0, (xr - t0) / (tk - t0), 0.0)
            c = np.where(tk1 > t1, (tk1 - xr) / (tk1 - t1), 0.0)
        b = a * b[:, :, :n] + c * b[:, :, 1 : n + 1]
    return b


def _full_knots(x, interior, order):
    """FITPACK's knot vector: the ends repeated order + 1 times."""
    p = interior.shape[0]
    lo = np.full((p, order + 1), x[0])
    hi = np.full((p, order + 1), x[-1])
    return np.concatenate([lo, interior, hi], axis=1)


def _support(b, used):
    """What the channels `used` (P, C) fix of the splines with basis `b`
    (P, C, K): `(spare, lost)`. `spare` (P, K) marks functions without a
    channel of their own: setting their coefficients to 0 leaves the rest
    determined, by the Schoenberg-Whitney condition (as many channels as
    functions, in ascending order, one in each support). `lost` (P, C)
    marks the channels where the spline's value then depends on that choice.

    Counting channels is not enough: a mask can leave a function with none,
    or two functions with one between them. No tolerance is involved (#646)."""
    p, c, n = b.shape
    rows, channel = np.arange(p), np.arange(c)
    inside = b > 0
    spare = np.zeros((p, n), bool)
    first = np.zeros(p, np.int64)
    own = np.zeros((p, n), np.int64)
    for k in range(n):
        hit = used & inside[:, :, k] & (channel >= first[:, None])
        found, own[:, k] = hit.any(axis=1), hit.argmax(axis=1)
        spare[:, k] = ~found
        first = np.where(found, own[:, k] + 1, first)
    # A function whose own channel also lies in the support of a loose one
    # could give that channel up, so it is loose as well.
    loose = spare.copy()
    if loose.any():
        for _ in range(n):
            touched = (inside[rows[:, None], own] & loose[:, None, :]).any(axis=2)
            grown = loose | touched
            if np.array_equal(grown, loose):
                break
            loose = grown
    lost = (inside & loose[:, None, :]).any(axis=2) & ~used
    return spare, lost


def _inverses(a):
    """The inverses of the matrices `a` (P, K, K); NaN for a singular one."""
    try:
        return np.linalg.inv(a)
    except np.linalg.LinAlgError:
        out = np.full(a.shape, np.nan)
        for i, matrix in enumerate(a):
            with contextlib.suppress(np.linalg.LinAlgError):
                out[i] = np.linalg.inv(matrix)
        return out


class _Projection:
    """The weighted least-squares fits of spectra that share the basis `b`
    (C, K) and the weights `w` (C,), from the design matrix itself: the
    normal equations square its condition number, and lose the fit where only
    a few channels at the edge of a function's support hold it. Every
    function stays in: which ones to leave out (`_support`'s `spare`) matters
    to nothing the data fix, but the wrong choice can leave a singular
    matrix. `noise` (C,) is the fit's noise per channel for data with unit
    noise. The fit is NaN in the channels `lost` (C,) and in those that the
    data do not fix in double precision."""

    def __init__(self, b, w, lost):
        used = w > 0
        root = np.sqrt(w[used])
        d = root[:, None] * b[used]
        scale = np.sqrt((d**2).sum(axis=0))
        scale[scale == 0] = 1
        u, s, vt = np.linalg.svd(d / scale, full_matrices=False)
        kept = s > s[0] * max(d.shape) * np.finfo(float).eps
        rows, v = b / scale, vt[kept].T
        part = rows @ v
        self.used, self.root, self.u = used, root, u[:, kept]
        self.rest = part[~used] / s[kept]
        self.noise = np.zeros(len(b))
        self.noise[used] = np.sqrt((self.u**2).sum(axis=1)) / root
        self.noise[~used] = np.sqrt((self.rest**2).sum(axis=1))
        # What is left of a channel's row outside the directions the data fix.
        left = np.linalg.norm(rows - part @ v.T, axis=1)
        free = (left > 1e-9 * np.linalg.norm(rows, axis=1)) & ~used
        self.lost = lost | free

    def fit(self, y):
        """The fit (C,) of the spectrum `y`. In the channels used it is the
        projection of the data, which divides by no singular value."""
        inner = self.u.T @ (self.root * y[self.used])
        out = np.empty(len(y))
        out[self.used] = self.u @ inner / self.root
        out[~self.used] = self.rest @ inner
        out[self.lost] = np.nan
        return out


def _key(knots, w):
    """What the pixels that can share a `_Projection` have in common."""
    return knots.tobytes(), w.tobytes()


def _solve(x, knots, order, y, w, finite, shared):
    """The fits (P, C) of a block of spectra and their noise per channel for
    data with unit noise; NaN where the channels used do not determine the
    fit. The pixels whose normal equations lose precision get a
    `_Projection`; the last few are kept in `shared`, by `_key`."""
    b = bspline_basis(x, _full_knots(x, knots, order), order)
    a = np.einsum("pck,pc,pcl->pkl", b, w, b, optimize=True)
    r = np.einsum("pck,pc->pk", b, w * y, optimize=True)
    used = w > 0
    spare, lost = _support(b, used)
    pixel, k = np.nonzero(spare)
    a[pixel, k, :] = a[pixel, :, k] = r[pixel, k] = 0
    a[pixel, k, k] = 1
    inverse = _inverses(a)
    diagonal = np.einsum("pkk->pk", inverse)
    inflation = np.einsum("pkk->pk", a) * diagonal
    good = ((diagonal > 0) & (inflation < MAX_INFLATION)).all(axis=1)
    poor = np.flatnonzero(~good)
    a[poor], r[poor] = np.eye(a.shape[1]), 0
    coef = np.linalg.solve(a, r[..., None])[..., 0]
    fit = np.einsum("pck,pk->pc", b, coef, optimize=True)
    fit[lost] = np.nan
    # The standard deviation of the fit per channel, for data with unit
    # noise: sqrt(b' A^-1 b). It depends on the knots and the mask alone.
    sigma = np.zeros(fit.shape)
    rows = np.flatnonzero((finite & ~used).any(axis=1))
    var = np.einsum("pcl,pcl->pc", b[rows] @ inverse[rows], b[rows])
    sigma[rows] = np.sqrt(np.where(var > 0, var, 0))
    for i in poor:
        key = _key(knots[i], w[i])
        if key not in shared:
            while len(shared) >= MAX_SHARED:
                del shared[next(iter(shared))]
            shared[key] = _Projection(b[i], w[i], lost[i])
        fit[i], sigma[i] = shared[key].fit(y[i]), shared[key].noise
    return fit, sigma


def fit_spectra(freq_hz, spectra, weights, order=3, segments_kms=1000.0,
                seed=0, jitter=True):  # fmt: skip
    """The continuum of each spectrum: `spectra` and `weights` (P, C) in the
    pixel order contsub loops in; weight 0 leaves a channel out. Each pixel
    draws its own knot jitter from one generator seeded by `seed`, in
    order. Returns (P, C) float64; NaN where the usable channels do not
    determine the spline, which is everywhere for a pixel without any."""
    spectra, weights = np.asarray(spectra), np.asarray(weights)
    p, c = spectra.shape
    out = np.full((p, c), np.nan)
    blocks = _fit_blocks(
        freq_hz, p, lambda sl: (spectra[sl], weights[sl]), order, segments_kms,
        seed, jitter,
    )  # fmt: skip
    for sl, fit, _ in blocks:
        out[sl] = fit
    return out


def _fit_blocks(freq_hz, p, block, order, segments_kms, seed, jitter):
    """`fit_spectra` one block of pixels at a time: yields (slice, fit,
    noise) for consecutive slices of the P pixels, `block(slice)` giving
    that block's (spectra, weights) (n, C) in the frequency order of
    `freq_hz`; `noise` (n,) is the largest noise of the fit over the masked
    channels that hold data and have a fit, for data with unit noise. The
    blocks are the ones the solve always used and the jitter of all P
    pixels is drawn first, so the fits are the bytes of one whole-cube
    call (#547)."""
    x = np.asarray(freq_hz, float)
    if np.any(np.diff(x) == 0):
        raise ImContSubError("the spectral axis repeats a frequency")
    flip = x[0] > x[-1]
    if flip:
        x = x[::-1]
    c = x.size
    _, interior, half = knot_layout(x, segments_kms)
    rng = np.random.default_rng(seed)
    if jitter and half > 0:
        shift = rng.integers(-half, half, size=(p, interior.size))
    else:
        shift = np.zeros((p, interior.size), int)
    knots = x[interior[None, :] + shift]
    step = max(1, (64 << 20) // (8 * c * (interior.size + order + 1) * 3))
    shared = {}
    for lo in range(0, p, step):
        sl = slice(lo, min(lo + step, p))
        spectra, weights = block(sl)
        if flip:
            spectra, weights = spectra[:, ::-1], weights[:, ::-1]
        w = np.where(np.isfinite(spectra), np.asarray(weights, float), 0.0)
        y = np.where(w > 0, spectra, 0.0)
        finite = np.isfinite(spectra)
        fit, sigma = np.empty(y.shape), np.zeros(y.shape)
        rows = slice(None)
        if lo == 0 and not shift.any():
            # The same knots everywhere: learn from one pixel whether they
            # need a projection, before the whole block tries without.
            _solve(x, knots[:1], order, y[:1], w[:1], finite[:1], shared)
        if shared:
            keys = [_key(k, v) for k, v in zip(knots[sl], w)]
            for i, key in enumerate(keys):
                if key in shared:
                    fit[i], sigma[i] = shared[key].fit(y[i]), shared[key].noise
            rows = np.array([i for i, key in enumerate(keys) if key not in shared], int)
        if isinstance(rows, slice) or rows.size:
            fit[rows], sigma[rows] = _solve(
                x, knots[sl][rows], order, y[rows], w[rows], finite[rows], shared
            )
        masked = finite & (w == 0) & ~np.isnan(fit)
        noise = np.where(masked, sigma, 0).max(axis=1)
        yield sl, (fit[:, ::-1] if flip else fit), noise


def _spectral_axis(header):
    if header.get("CTYPE3") != "FREQ":
        raise ImContSubError(
            f"axis 3 is {header.get('CTYPE3')!r}; imcontsub takes a FREQ axis "
            "(write the cube without --velocity)"
        )
    n = int(header["NAXIS3"])
    return header["CRVAL3"] + (np.arange(n) + 1 - header["CRPIX3"]) * header["CDELT3"]


def subtract(
    cube,
    prefix=None,
    mask=None,
    order=3,
    segments_kms=1000.0,
    seed=0,
    jitter=True,
    fit_tol=0.0,
    overwrite=False,
    blank_noise=0.0,
):
    """Continuum-subtract the FITS `cube` (axes RA, DEC, FREQ[, STOKES 1]):
    writes `<prefix>-cont.fits` and `<prefix>-line.fits` (prefix default
    `<cube without .fits>-contsub`). `mask`: a FITS cube of the same shape,
    non-zero on the line (left out of the fit). `fit_tol` (percent): a
    spectrum with more of its channels masked is not fitted (NaN), as
    contsub's --cont-fit-tol; 0 fits every spectrum. `blank_noise`: a
    spectrum whose continuum is noisier than this many times the channel
    noise in a masked channel is NaN; 0 keeps every one (#670). Returns a summary:
    `skipped` spectra by `fit_tol`, `unfitted` ones without a continuum in
    any channel, and `underdetermined` ones with data in channels where the
    unmasked channels do not determine the continuum: those are NaN. `noisy`
    ones have a continuum noisier than `NOISE_LIMIT` in a masked channel,
    `masked_noise` is the largest such noise and `blanked` the number that
    `blank_noise` made NaN. The outputs have the cube's floating-point type;
    those of an integer cube are float32, or float64 from 32 bits on."""
    from astropy.io import fits

    cube = Path(cube)
    prefix = Path(prefix) if prefix else cube.with_name(cube.stem + "-contsub")
    outs = (Path(f"{prefix}-cont.fits"), Path(f"{prefix}-line.fits"))
    if not overwrite and any(o.exists() for o in outs):
        raise ImContSubError(f"{outs[0]} or {outs[1]} exists; pass overwrite")
    with fits.open(cube, memmap=False) as hdul:
        header, data = hdul[0].header, hdul[0].data
    freq = _spectral_axis(header)
    if freq.size < int(order) + 1:
        raise ImContSubError(
            f"cube has {freq.size} channels; spline order {int(order)} needs at least "
            f"{int(order) + 1}"
        )
    stokes = data.ndim == 4
    if stokes and data.shape[0] != 1:
        raise ImContSubError("one Stokes plane expected")
    d3 = data[0] if stokes else data  # (chan, dec, ra), the cube's own dtype
    if mask is not None:
        with fits.open(mask, memmap=False) as m:
            md = np.asarray(m[0].data)
        md = md[0] if md.ndim == 4 else md
        if md.shape != d3.shape:
            raise ImContSubError(f"mask shape {md.shape}, cube {d3.shape}")
        keep = ~(md != 0)
        del md
    else:
        keep = None
    _, ny, nx = d3.shape
    dtype = data.dtype.newbyteorder("=")
    if dtype.kind != "f":
        # An integer holds neither NaN nor the continuum's fractions.
        dtype = np.result_type(dtype, np.float32)
    header.remove("BLANK", ignore_missing=True)  # integers only
    cont_out = np.empty(d3.shape, dtype)
    line_out = np.empty(d3.shape, dtype)

    # contsub loops `for ra: for dec:`: pixel ra * ny + dec. Blocks of
    # those pixels go from the cube (as float64) into the fit and back out
    # in the cube's dtype; no whole-cube float64 copy (#547).
    def pixels(sl):
        idx = np.arange(sl.start, sl.stop)
        return idx % ny, idx // ny  # dec, ra

    last = {}

    def block(sl):
        if last.get("start") == sl.start:
            return last["spectra"], last["weights"]
        dec, ra = pixels(sl)
        spectra = d3[:, dec, ra].T.astype(float)
        if keep is None:
            weights = np.ones(spectra.shape)
        else:
            weights = keep[:, dec, ra].T.astype(float)
        weights[~np.isfinite(spectra)] = 0
        last.update(start=sl.start, spectra=spectra, weights=weights)
        return spectra, weights

    skipped = unfitted = underdetermined = noisy = blanked = 0
    worst = 0.0
    for sl, fit, noise in _fit_blocks(
        freq, nx * ny, block, order, segments_kms, seed, jitter
    ):
        spectra, weights = block(sl)
        short = (np.isnan(fit) & np.isfinite(spectra)).any(axis=1)
        if fit_tol > 0:
            masked = 1 - weights.mean(axis=1)
            over = masked > fit_tol / 100
            fit[over] = np.nan
            skipped += int(over.sum())
            short &= ~over
            noise[over] = 0
        underdetermined += int(short.sum())
        noisy += int((noise > NOISE_LIMIT).sum())
        worst = max(worst, float(noise.max()))
        if blank_noise > 0:
            fit[noise > blank_noise] = np.nan
            blanked += int((noise > blank_noise).sum())
        unfitted += int(np.isnan(fit).all(axis=1).sum())
        dec, ra = pixels(sl)
        cont_out[:, dec, ra] = fit.astype(dtype).T
        line_out[:, dec, ra] = (spectra - fit).astype(dtype).T
    if stokes:
        cont_out, line_out = cont_out[None], line_out[None]
    fits.PrimaryHDU(cont_out, header).writeto(outs[0], overwrite=overwrite)
    fits.PrimaryHDU(line_out, header).writeto(outs[1], overwrite=overwrite)
    return {
        "cont": str(outs[0]),
        "line": str(outs[1]),
        "pixels": nx * ny,
        "skipped": skipped,
        "unfitted": unfitted,
        "underdetermined": underdetermined,
        "noisy": noisy,
        "masked_noise": min(worst, np.finfo(float).max),  # JSON has no infinity
        "blanked": blanked,
    }


def warnings(summary):
    """The warnings for `subtract`'s summary, as a list of lines."""
    makers = (underdetermined_warning, noise_warning, blanked_warning)
    return [text for text in (make(summary) for make in makers) if text]


def noise_warning(summary):
    """The warning for `subtract`'s `noisy` spectra, or None (#670)."""
    count = summary["noisy"]
    if not count:
        return None
    return (
        f"line imcontsub: warning: in {count} of {summary['pixels']} spectra the "
        f"continuum under the mask is noisier than a single channel (up to "
        f"{summary['masked_noise']:.3g} times): the spline extrapolates there, and "
        "the line flux can be wrong. Longer segments, a lower order or a smaller "
        "mask help"
    )


def blanked_warning(summary):
    """The warning for the spectra `blank_noise` made NaN, or None (#670)."""
    count = summary["blanked"]
    if not count:
        return None
    return (
        f"line imcontsub: warning: {count} of {summary['pixels']} spectra are NaN in "
        "both cubes: their continuum under the mask is noisier than blank_noise "
        "allows"
    )


def underdetermined_warning(summary):
    """The warning for `subtract`'s `underdetermined` pixels, or None."""
    count = summary["underdetermined"]
    if not count:
        return None
    return (
        f"line imcontsub: warning: in {count} of {summary['pixels']} spectra the "
        "unmasked channels do not determine the continuum spline everywhere, for "
        "example under a wide mask; those channels are NaN in both cubes. Longer "
        "segments, a lower order or a smaller mask would fit them"
    )
