# SPDX-License-Identifier: MIT
"""caracal-compare-430: the row's flux sources, from arm K's image alone (caracal-compare-430.md 4).

    python sources.py CAT_K.json K_PRE OUT.json [--radius 0.95] [--min-snr 10]

CAT_K.json is flux.py's PyBDSF catalogue of K's final image (`flux.py bdsf K_PRE`). A
source is kept when it lies within RADIUS degrees of the image centre and its total flux
is at least MIN_SNR times K's robust residual rms there, as #65's rule (peak >= 10 sigma
of the comparator). Written before R exists, so R cannot choose its sources. OUT.json
is score.py final's SOURCES file ({"rule", "sources": [{ra_deg, dec_deg}]}).
"""

import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits


def main(cat, pre, out, *opts):
    radius = float(opts[opts.index("--radius") + 1]) if "--radius" in opts else 0.95
    snr = float(opts[opts.index("--min-snr") + 1]) if "--min-snr" in opts else 10.0
    with fits.open(f"{pre}-MFS-residual.fits") as h:
        res, hd = np.asarray(h[0].data, float).squeeze(), h[0].header
    ny, nx = res.shape
    y, x = np.mgrid[:ny, :nx]
    r = np.hypot(x - hd["CRPIX1"] + 1, y - hd["CRPIX2"] + 1) * abs(hd["CDELT2"])
    v = res[r <= radius]
    sigma = float(1.4826 * np.median(np.abs(v - np.median(v))))
    ra0, dec0 = np.radians(hd["CRVAL1"]), np.radians(hd["CRVAL2"])
    keep = []
    for s in json.loads(Path(cat).read_text()):
        ra, dec = np.radians(s["ra"]), np.radians(s["dec"])
        d = np.degrees(np.arccos(np.clip(np.sin(dec) * np.sin(dec0)
                       + np.cos(dec) * np.cos(dec0) * np.cos(ra - ra0), -1, 1)))  # fmt: skip
        if d <= radius and s["total_flux"] >= snr * sigma:
            keep.append(
                {
                    "ra_deg": s["ra"],
                    "dec_deg": s["dec"],
                    "k_total_flux_jy": s["total_flux"],
                }
            )
    res = {"rule": f"PyBDSF on K, within {radius} deg, total flux >= {snr} x K's residual robust rms",
           "image": pre, "sigma_jy": sigma, "sources": keep}  # fmt: skip
    Path(out).write_text(json.dumps(res, indent=1))
    print(
        json.dumps({k: v for k, v in res.items() if k != "sources"} | {"n": len(keep)})
    )


if __name__ == "__main__":
    main(*sys.argv[1:])
