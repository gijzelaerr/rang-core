# SPDX-License-Identifier: MIT
"""Arm O of row L12 (README section 2): contsub 1.0.5's own fit code with a
seeded generator, run inside the Stimela image stimela/contsub:1.0.5
(/venv/bin/python). contsub's `imcontsub` draws the knot jitter from an
unseeded `default_rng(SeedSequence())`; here the generator is replaced by
`default_rng(SEED)`, the cube is one block (pixel loop `for ra: for dec:`
over the whole image), no mask, `fit_tol` 0, as `imcontsub` with
`--order ORDER --segments S`. Writes PREFIX-cont.fits and PREFIX-line.fits
as imcontsub does (continuum in the cube's dtype, line = cube - continuum).

  contsub_seeded.py CUBE PREFIX ORDER SEGMENTS SEED
"""

import json
import sys
import time

import numpy as np
from astropy.io import fits
from contsub.fitfuncs import FitBSpline
from contsub.image_plane import ContSub
from contsub.utils import zds_from_fits


def main(cube, prefix, order, segments, seed):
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
                "imax": int(fitfunc.imax),
                "dv_kms": float(fitfunc.dv),
                "xspec_first_last": [float(xspec[0]), float(xspec[-1])],
                "seconds": round(time.perf_counter() - t0, 1),
            }
        )
    )


if __name__ == "__main__":
    main(*sys.argv[1:])
