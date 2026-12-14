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
instead of FITPACK, so rang needs no SciPy. With the same knots the two
agree to rounding; gate L-1 compares them within 1e-3 x rms with contsub
fed the same seed (local: contsub needs Python < 3.13 and Stimela).
Not ported: contsub's sigma-clip automask (a 3-D erosion) and its chained
iterations; `fit_tol` is.
"""

from pathlib import Path

import numpy as np

KM_S = 3e5  # contsub's speed of light in km/s


class ImContSubError(Exception):
    """Refused: the message says why."""


def knot_layout(freq_hz, segments_kms):
    """contsub's (imax, interior knot channels, jitter half-width): the
    channel velocity width dv from the two highest and the two lowest
    frequencies, imax = nchan // (segments // dv) + 1 segments, interior
    knots at linspace(0, nchan, imax)[1:-1], jitter (nchan // imax) // 8."""
    x = np.asarray(freq_hz, float)
    nchan = x.size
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
    closed on the right, as FITPACK evaluates it."""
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


def fit_spectra(freq_hz, spectra, weights, order=3, segments_kms=1000.0,
                seed=0, jitter=True):  # fmt: skip
    """The continuum of each spectrum: `spectra` and `weights` (P, C) in the
    pixel order contsub loops in; weight 0 leaves a channel out. Each pixel
    draws its own knot jitter from one generator seeded by `seed`, in
    order. Returns (P, C) float64; NaN for a pixel with no usable channel
    or too few for its spline."""
    x = np.asarray(freq_hz, float)
    if np.any(np.diff(x) == 0):
        raise ImContSubError("the spectral axis repeats a frequency")
    flip = x[0] > x[-1]
    if flip:
        x, spectra, weights = x[::-1], spectra[:, ::-1], weights[:, ::-1]
    p, c = spectra.shape
    _, interior, half = knot_layout(x, segments_kms)
    rng = np.random.default_rng(seed)
    if jitter and half > 0:
        shift = rng.integers(-half, half, size=(p, interior.size))
    else:
        shift = np.zeros((p, interior.size), int)
    knots = x[interior[None, :] + shift]
    w = np.where(np.isfinite(spectra), np.asarray(weights, float), 0.0)
    y = np.where(w > 0, spectra, 0.0)
    out = np.full((p, c), np.nan)
    step = max(1, (64 << 20) // (8 * c * (interior.size + order + 1) * 3))
    for lo in range(0, p, step):
        sl = slice(lo, lo + step)
        b = bspline_basis(x, _full_knots(x, knots[sl], order), order)
        a = np.einsum("pck,pc,pcl->pkl", b, w[sl], b, optimize=True)
        r = np.einsum("pck,pc->pk", b, w[sl] * y[sl], optimize=True)
        ok = (w[sl] > 0).sum(axis=1) >= b.shape[2]
        coef = np.zeros(r.shape)
        if ok.any():
            try:
                coef[ok] = np.linalg.solve(a[ok], r[ok][..., None])[..., 0]
            except np.linalg.LinAlgError:
                for i in np.flatnonzero(ok):
                    coef[i] = np.linalg.lstsq(a[i], r[i], rcond=None)[0]
        fit = np.einsum("pck,pk->pc", b, coef, optimize=True)
        fit[~ok] = np.nan
        out[sl] = fit
    return out[:, ::-1] if flip else out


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
):
    """Continuum-subtract the FITS `cube` (axes RA, DEC, FREQ[, STOKES 1]):
    writes `<prefix>-cont.fits` and `<prefix>-line.fits` (prefix default
    `<cube without .fits>-contsub`). `mask`: a FITS cube of the same shape,
    non-zero on the line (left out of the fit). `fit_tol` (percent): a
    spectrum with more of its channels masked is not fitted (NaN), as
    contsub's --cont-fit-tol; 0 fits every spectrum. Returns a summary."""
    from astropy.io import fits

    cube = Path(cube)
    prefix = Path(prefix) if prefix else cube.with_name(cube.stem + "-contsub")
    outs = (Path(f"{prefix}-cont.fits"), Path(f"{prefix}-line.fits"))
    if not overwrite and any(o.exists() for o in outs):
        raise ImContSubError(f"{outs[0]} or {outs[1]} exists; pass overwrite")
    with fits.open(cube, memmap=False) as hdul:
        header, data = hdul[0].header, np.asarray(hdul[0].data, float)
    freq = _spectral_axis(header)
    stokes = data.ndim == 4
    if stokes and data.shape[0] != 1:
        raise ImContSubError("one Stokes plane expected")
    d3 = data[0] if stokes else data  # (chan, dec, ra)
    if mask is not None:
        with fits.open(mask, memmap=False) as m:
            md = np.asarray(m[0].data)
        md = md[0] if md.ndim == 4 else md
        if md.shape != d3.shape:
            raise ImContSubError(f"mask shape {md.shape}, cube {d3.shape}")
        keep = ~(md != 0)
    else:
        keep = np.ones(d3.shape, bool)
    nchan, ny, nx = d3.shape
    # contsub loops `for ra: for dec:`: pixel (ra, dec) in that order.
    spectra = d3.transpose(2, 1, 0).reshape(nx * ny, nchan)
    weights = keep.transpose(2, 1, 0).reshape(nx * ny, nchan).astype(float)
    weights[~np.isfinite(spectra)] = 0
    cont = fit_spectra(freq, spectra, weights, order, segments_kms, seed, jitter)
    skipped = 0
    if fit_tol > 0:
        masked = 1 - weights.mean(axis=1)
        over = masked > fit_tol / 100
        cont[over] = np.nan
        skipped = int(over.sum())
    cont3 = cont.reshape(nx, ny, nchan).transpose(2, 1, 0)
    dtype = np.asarray(fits.getdata(cube, memmap=False)).dtype.newbyteorder("=")
    cont_out = cont3.astype(dtype)
    line_out = (d3 - cont3).astype(dtype)
    if stokes:
        cont_out, line_out = cont_out[None], line_out[None]
    fits.PrimaryHDU(cont_out, header).writeto(outs[0], overwrite=overwrite)
    fits.PrimaryHDU(line_out, header).writeto(outs[1], overwrite=overwrite)
    return {
        "cont": str(outs[0]),
        "line": str(outs[1]),
        "pixels": nx * ny,
        "skipped": skipped,
        "unfitted": int(np.isnan(cont).all(axis=1).sum()),
    }
