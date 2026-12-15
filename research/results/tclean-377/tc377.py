#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Issue #377 (research/tclean-xcheck-377.md): tclean(niter=0) on field 3,
DATA, 512 x 512 at 2 arcsec, Stokes I; FITS of image and PSF.

    casa-python tc377.py MS NAME natural|briggs ROBUST standard|wproject
"""

import sys

import casatasks

vis, name, weighting, robust, gridder = sys.argv[1:6]
casatasks.tclean(
    vis=vis, imagename=name, field="3", datacolumn="data", imsize=[512, 512],
    cell="2arcsec", specmode="mfs", stokes="I", niter=0, weighting=weighting,
    robust=float(robust), gridder=gridder, wprojplanes=-1 if gridder == "wproject" else 1,
    pblimit=-1e-6,
)  # fmt: skip
for ext in ("image", "psf"):
    casatasks.exportfits(f"{name}.{ext}", f"{name}.{ext}.fits", overwrite=True)
