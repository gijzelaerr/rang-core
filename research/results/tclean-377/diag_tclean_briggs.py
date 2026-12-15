#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Issue #377, post hoc diagnostic (note, Measured result): tclean briggs 0
standard with perchanweightdensity on (1) or off (0). Run in OUT.

    casa-python diag_tclean_briggs.py NAME 0|1
"""

import sys

import casatasks

name, pc = sys.argv[1], sys.argv[2] == "1"
casatasks.tclean(
    vis=sys.argv[3] if len(sys.argv) > 3 else "../held/a1-small.ms",
    imagename=name,
    field="3",
    datacolumn="data",
    imsize=[512, 512],
    cell="2arcsec",
    specmode="mfs",
    stokes="I",
    niter=0,
    weighting="briggs",
    robust=0.0,
    gridder="standard",
    pblimit=-1e-6,
    perchanweightdensity=pc,
)
for e in ("image", "psf"):
    casatasks.exportfits(f"{name}.{e}", f"{name}.{e}.fits", overwrite=True)
