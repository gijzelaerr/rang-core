# SPDX-License-Identifier: MIT
"""Did the G seeds change the data? applied.py SCRATCH OUT.json: per seed the hash
and the largest dirty, model and restored differences from `off` (Jy)."""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits

S, res = Path(sys.argv[1]), {}
for kind in ("final", "image"):
    off = S / kind / "off"
    for d in sorted((S / kind).glob("G_*")):
        r = {"gains_in_argv": "-apply-diagonal-gains" in (d / "argv.json").read_text()}
        for k in ("dirty", "model", "image"):
            f = f"image-MFS-{k}.fits"
            a, b = (fits.getdata(p / f).astype(float) for p in (d, off))
            r[k] = [
                hashlib.sha256((d / f).read_bytes()).hexdigest()[:12],
                float(abs(a - b).max()),
                int((a != b).sum()),
            ]
        res[f"{kind}/{d.name}"] = r
    res[f"{kind}/float32_ulp_at_peak_jy"] = float(
        np.spacing(np.float32(fits.getdata(off / "image-MFS-image.fits").max()))
    )
Path(sys.argv[2]).write_text(json.dumps(res, indent=1) + "\n")
for k, v in res.items():
    print(k, v)
