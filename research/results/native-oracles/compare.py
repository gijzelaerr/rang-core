# SPDX-License-Identifier: MIT
"""native-oracles: the correctness rules of research/native-oracles.md section 3.

    python compare.py wsclean REF_OUT OTHER_OUT dirty|clean
    python compare.py files REF_DIR OTHER_DIR      # SHA-256 of every file

wsclean: REF_OUT/OTHER_OUT hold WSClean's img-*.fits. Prints one JSON line.
"""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits


def load(p):
    return np.asarray(fits.getdata(p), dtype=np.float64).squeeze()


def wsclean(ref, oth, kind):
    ref, oth = Path(ref), Path(oth)
    res = {"kind": kind, "planes": {}}
    ok = True
    if kind == "dirty":
        names = sorted(p.name for p in ref.glob("img-*-dirty.fits"))
        names += sorted(p.name for p in ref.glob("img-*-psf.fits"))
        for n in names:
            a, b = load(ref / n), load(oth / n)
            r = float(np.max(np.abs(b - a)) / np.max(np.abs(a)))
            res["planes"][n] = r
            ok &= r <= 1e-4
        res["rule"] = "max|d| <= 1e-4 max|ref| per plane"
    else:
        for tag in ["MFS"] + [f"{k:04d}" for k in range(3)]:
            a, b = (
                load(ref / f"img-{tag}-image.fits"),
                load(oth / f"img-{tag}-image.fits"),
            )
            noise = float(np.std(load(ref / f"img-{tag}-residual.fits")))
            drms = float(np.std(b - a))
            ma, mb = (
                load(ref / f"img-{tag}-model.fits"),
                load(oth / f"img-{tag}-model.fits"),
            )
            flux = float(mb.sum() / ma.sum() - 1)
            peak = float(b.max() / a.max() - 1)
            res["planes"][tag] = {
                "diff_rms_over_noise": drms / noise,
                "model_flux_rel": flux,
                "peak_rel": peak,
                "ncomp_ref": int((ma != 0).sum()),
                "ncomp_other": int((mb != 0).sum()),
            }
            ok &= drms <= 0.1 * noise and abs(flux) <= 0.01 and abs(peak) <= 0.01
        res["rule"] = "diff rms <= 0.1 residual rms, model flux and peak within 1 %"
    res["pass"] = bool(ok)
    return res


def sha(d):
    d = Path(d)
    return {
        str(p.relative_to(d)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(d.rglob("*"))
        if p.is_file()
    }


def files(ref, oth):
    a, b = sha(ref), sha(oth)
    same = sorted(k for k in a if b.get(k) == a[k])
    diff = sorted(k for k in a if k in b and b[k] != a[k])
    only = sorted(set(a) ^ set(b))
    return {"equal": len(same), "differ": diff, "only_one_side": only}


if __name__ == "__main__":
    verb = sys.argv[1]
    out = wsclean(*sys.argv[2:5]) if verb == "wsclean" else files(*sys.argv[2:4])
    print(json.dumps(out))
