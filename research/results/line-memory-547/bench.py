"""#547: output SHA-256 and peak memory of one case, in a fresh process.

python bench.py OUTDIR CASE   (CASE: imc-<jitter>-<order>-<tol>, sc or sc64)
Prints one JSON line: case, sha256 of each output, ru_maxrss MiB, seconds.
"""

import hashlib
import json
import resource
import sys
import time
from pathlib import Path

import numpy as np
from astropy.io import fits

NZ, NY, NX = 512, 256, 256


def cube(out, descending):
    rng = np.random.default_rng(547)
    z = np.arange(NZ)
    cont = 1e-3 * (1 + 0.3 * np.sin(z / 90.0))[:, None, None]
    d = rng.normal(0, 1e-3, (NZ, NY, NX)).astype(np.float32) + cont.astype(np.float32)
    d[200:230, 100:140, 60:90] += 8e-3  # a line source
    d[:, 5, 7] = np.nan  # a blank spectrum
    d[17, 30:40, 30:40] = np.nan  # a blank patch
    h = fits.Header()
    h["CTYPE1"], h["CTYPE2"], h["CTYPE3"] = "RA---SIN", "DEC--SIN", "FREQ"
    h["CRPIX3"], h["CRVAL3"] = 1.0, 1.4e9
    h["CDELT3"] = -1e5 if descending else 1e5
    fits.PrimaryHDU(d, h).writeto(out / "cube.fits", overwrite=True)
    m = np.zeros(d.shape, np.float32)
    m[195:235, 95:145, 55:95] = 1
    fits.PrimaryHDU(m, h).writeto(out / "mask.fits", overwrite=True)


def sha(a):
    return hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()[:16]


def main():
    out, case = Path(sys.argv[1]), sys.argv[2]
    out.mkdir(parents=True, exist_ok=True)
    if case.startswith("imc"):
        _, jit, order, tol = case.split("-")
        cube(out, order == "desc")
        from rang import line_imcontsub

        t = time.time()
        r = line_imcontsub.subtract(
            out / "cube.fits", out / "o", mask=out / "mask.fits",
            jitter=jit == "j", seed=3, fit_tol=float(tol), overwrite=True,
        )  # fmt: skip
        dt = time.time() - t
        res = {k: sha(fits.getdata(r[k])) for k in ("cont", "line")}
        res["summary"] = {k: v for k, v in r.items() if k not in ("cont", "line")}
    else:
        cube(out, False)
        from rang import _core

        d = np.ascontiguousarray(fits.getdata(out / "cube.fits"), np.float32)
        mask = np.zeros(d.shape, np.uint8)
        t = time.time()
        recs = _core.smooth_clip(
            d, mask, NZ, NY, NX, [0.0, 3.0], [0, 3, 9], 4.0, 2.0, "mad", "negative", 0,
            *([True] if case == "sc64" else []),
        )
        dt = time.time() - t
        res = {"mask": sha(mask), "records": [dict(r) for r in recs]}
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    print(json.dumps({"case": case, **res, "maxrss_mib": round(rss), "s": round(dt, 1)}))


main()
