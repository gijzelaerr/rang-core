# SPDX-License-Identifier: MIT
"""Arm O of row L12 (README section 2): contsub 1.0.5's own fit code with a
seeded generator, run inside the Stimela image stimela/contsub:1.0.5
(/venv/bin/python). contsub's `imcontsub` draws the knot jitter from an
unseeded `default_rng(SeedSequence())`; here the generator is replaced by
`default_rng(SEED)`, the cube is one block (pixel loop `for ra: for dec:`
over the whole image), no mask, `fit_tol` 0, as `imcontsub` with
`--order ORDER --segments S`. Writes PREFIX-cont.fits and PREFIX-line.fits
as imcontsub does (continuum in the cube's dtype, line = cube - continuum).

  contsub_seeded.py CUBE PREFIX ORDER SEGMENTS SEED [zero-width]

`zero-width` (README section 6, the 1,000 km/s row): contsub 1.0.5 draws each
knot's jitter as `rng.integers(-h, h)` with h = (nchan // imax) // 8. On a grid
where h is 0 that call raises (`high <= low`), so contsub exits before any fit.
With `zero-width` the generator answers a draw with low == high == 0 by 0 (no
jitter, as h = 0 means) and passes every other draw to the seeded generator,
so a run with h > 0 is unchanged. Nothing else in contsub is touched.
"""

import json
import sys
import time

import numpy as np


class ZeroWidth:
    """The seeded generator, with a draw over the empty range [0, 0) answered
    by 0 instead of an error; counts those draws."""

    def __init__(self, rng):
        self.rng = rng
        self.zero_draws = 0

    def integers(self, low, high=None, size=None, *args, **kwargs):
        if high is not None and low == 0 and high == 0:
            self.zero_draws += 1
            return 0 if size is None else np.zeros(size, np.int64)
        return self.rng.integers(low, high, size, *args, **kwargs)

    def __getattr__(self, name):
        return getattr(self.rng, name)


from astropy.io import fits
from contsub.fitfuncs import FitBSpline
from contsub.image_plane import ContSub
from contsub.utils import zds_from_fits


def main(cube, prefix, order, segments, seed, mode=""):
    t0 = time.perf_counter()
    with fits.open(cube, memmap=False) as h:
        header = h[0].header
        nra = h[0].data.shape[-1]
    zds = zds_from_fits(
        cube, chunks={"ra": nra, "dec": None, "spectral": None}, add_freqs=True
    )
    data = zds.DATA
    if "stokes" in data.dims:
        data = data[..., 0]
    arr = np.asarray(data.data.compute())  # (ra, dec, spectral)
    xspec = np.asarray(zds.FREQS.data)
    fitfunc = FitBSpline(int(order), float(segments))
    fitfunc.rng = np.random.default_rng(int(seed))
    if mode == "zero-width":
        fitfunc.rng = ZeroWidth(fitfunc.rng)
    elif mode:
        raise SystemExit(f"unknown mode {mode!r}")
    mask = np.ones(arr.shape, bool)
    cont = ContSub(fitfunc, nomask=False, fit_tol=0).fitContinuum(xspec, arr, mask)
    cont_fits = cont.transpose(2, 1, 0)  # (spectral, dec, ra)
    with fits.open(cube, memmap=False) as h:
        d = h[0].data
    if d.ndim == 4:
        cont_fits = cont_fits[None]
    cont_fits = cont_fits.astype(d.dtype)
    fits.PrimaryHDU(cont_fits, header).writeto(f"{prefix}-cont.fits")
    fits.PrimaryHDU((d - cont_fits).astype(d.dtype), header).writeto(
        f"{prefix}-line.fits"
    )
    print(
        json.dumps(
            {
                "contsub_seeded": cube,
                "prefix": prefix,
                "order": int(order),
                "segments": float(segments),
                "seed": int(seed),
                "mode": mode or "as shipped",
                "zero_width_draws": getattr(fitfunc.rng, "zero_draws", None),
                "imax": int(fitfunc.imax),
                "dv_kms": float(fitfunc.dv),
                "xspec_first_last": [float(xspec[0]), float(xspec[-1])],
                "seconds": round(time.perf_counter() - t0, 1),
            }
        )
    )


if __name__ == "__main__":
    main(*sys.argv[1:])
