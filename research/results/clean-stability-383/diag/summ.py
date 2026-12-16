# SPDX-License-Identifier: MIT
"""#383 section 7, D2: rang.stability's report for nine separately run
cleans (python summ.py DIR K > DIR/stability.json; writes DIR/stability-std.fits)."""
import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits
from rang.stability import products, summarise

d, k = Path(sys.argv[1]), int(sys.argv[2])
prefixes = [d / f"run-{n}" for n in range(k + 1)]
report, std = summarise(prefixes)
report.update({"k": k, "amplitude": 7.6e-7, "issue": 383, "arm": "D2 -multiscale-max-scales 6"})
with fits.open(products(prefixes[0])["image"]) as h:
    shape, header = h[0].data.shape, h[0].header.copy()
fits.writeto(d / "stability-std.fits", std.reshape(shape).astype(np.float32), header, overwrite=True)
print(json.dumps(report, indent=1))
