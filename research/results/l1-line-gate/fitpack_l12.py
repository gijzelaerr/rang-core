# SPDX-License-Identifier: MIT
"""Arm F of row L12 at 1,000 km/s (README section 6): the continuum by SciPy's
FITPACK, independent of rang's and contsub's code. Per pixel, a cubic
least-squares spline with fixed interior knots, `splrep(x, y, w, t=knots, k=3,
task=-1)` and `splev`, on the ascending frequency axis. The knots are contsub
1.0.5's rule (README section 2: dv from the two highest and two lowest
frequencies, imax = nchan // (segments // dv) + 1, interior knots at
x[linspace(0, nchan, imax)[1:-1]]) with no jitter, as its half-width is 0 on
this grid. No mask; NaN channels left out; a pixel with too few channels is NaN.
Writes PREFIX-cont.fits and PREFIX-line.fits in the cube's dtype.

  fitpack_l12.py CUBE PREFIX ORDER SEGMENTS
"""

import json
import sys
import time

import numpy as np
from astropy.io import fits
from astropy.wcs import WCS
from scipy.interpolate import splev, splrep

KM_S = 3e5  # contsub's


def knots(x, segments):
    hi, lo = np.sort(x)[-2:], np.sort(x)[:2]
    dv = (abs(hi[1] - hi[0]) / hi.mean() + abs(lo[1] - lo[0]) / lo.mean()) / 2 * KM_S
    per = segments // dv
    imax = int(x.size / per) + 1
    interior = np.linspace(0, x.size, imax, dtype=int)[1:-1]
    return interior, (x.size // imax) // 8, dv


def main(cube, prefix, order, segments):
    t0 = time.perf_counter()
    with fits.open(cube, memmap=False) as h:
        header, data = h[0].header, np.asarray(h[0].data)
    spec = data[0] if data.ndim == 4 else data  # (spectral, dec, ra)
    w = WCS(header).sub(["spectral"])
    freq = w.pixel_to_world_values(np.arange(spec.shape[0]))
    freq = np.asarray(freq, float).ravel()
    asc = np.argsort(freq)
    x = freq[asc]
    interior, half, dv = knots(x, float(segments))
    if half != 0:
        raise SystemExit(f"jitter half-width {half}: this arm is for half-width 0 only")
    t = x[interior]
    flat = spec[asc].reshape(spec.shape[0], -1).astype(float)
    cont = np.full(flat.shape, np.nan)
    k = int(order)
    for i in range(flat.shape[1]):
        y = flat[:, i]
        ok = np.isfinite(y)
        if ok.sum() < t.size + k + 1:
            continue
        wt = ok.astype(float)
        tck = splrep(x, np.where(ok, y, 0.0), w=wt, t=t, k=k, task=-1)
        cont[:, i] = splev(x, tck)
    cont = cont.reshape(spec.shape)
    out = np.empty_like(cont)
    out[asc] = cont
    if data.ndim == 4:
        out = out[None]
    out = out.astype(data.dtype)
    fits.PrimaryHDU(out, header).writeto(f"{prefix}-cont.fits")
    fits.PrimaryHDU((data - out).astype(data.dtype), header).writeto(
        f"{prefix}-line.fits"
    )
    print(json.dumps({"fitpack_l12": cube, "prefix": prefix, "order": k,
                      "segments": float(segments), "dv_kms": float(dv),
                      "interior_knots": int(t.size),
                      "seconds": round(time.perf_counter() - t0, 1)}))  # fmt: skip


if __name__ == "__main__":
    main(*sys.argv[1:])
