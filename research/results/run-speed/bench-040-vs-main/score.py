"""Score v0.4.0 against main on dev-smoke: FITS (section 7 style), selfcal gains,
JSON report key differences. argv: V040_DIR MAIN_DIR OUT_JSON"""
import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits

a, b, outp = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
res = {"v040": str(a), "main": str(b), "images": {}, "gains": {}, "reports": {}}


def data(p):
    return np.asarray(fits.getdata(p), np.float64).squeeze()


def mad_sigma(x):
    x = x[np.isfinite(x)]
    return 1.4826 * np.median(np.abs(x - np.median(x)))


for d in ("image/ILTJ153010", "selfcal/ILTJ153010/final"):
    ra, rb = a / "run" / d, b / "run" / d
    rep = {}
    sig = mad_sigma(data(ra / "image-MFS-residual.fits"))
    rep["residual_mad_sigma_v040"] = sig
    for f in sorted(p.name for p in ra.glob("*.fits")):
        x, y = data(ra / f), data(rb / f)
        dm = float(np.nanmax(np.abs(x - y)))
        pk = float(np.nanmax(np.abs(x)))
        rep[f] = {"max_abs_diff": dm, "over_peak": dm / pk if pk else None,
                  "over_sigma": dm / sig}
        if "model" in f:
            rep[f]["sum_v040"] = float(np.nansum(x))
            rep[f]["sum_main"] = float(np.nansum(y))
    for side, root in (("v040", ra), ("main", rb)):
        r = json.loads((root / "image-report.json").read_text())
        keep = {}
        for k in ("components", "major_cycles", "cycles", "iterations", "stop", "stop_reason"):
            if k in r:
                keep[k] = r[k]
        clean = r.get("clean") or {}
        for k in ("components", "major_cycles", "minor_iterations", "stop"):
            if k in clean:
                keep["clean." + k] = clean[k]
        rep["report_" + side] = keep
    res["images"][d] = rep

# selfcal gains: QuartiCal store, every partition's gains array
try:
    from rang.formats import quartical_store as qs

    st = "run/selfcal/ILTJ153010/round-1/gains.qc"
    ga, gb = qs.read(a / st), qs.read(b / st)
    for term in ga:
        for pa_, pb_ in zip(ga[term], gb[term]):
            x = np.asarray(pa_.variables["gains"].data)
            y = np.asarray(pb_.variables["gains"].data)
            fa = np.asarray(pa_.variables["gain_flags"].data) if "gain_flags" in pa_.variables else 0
            ok = np.isfinite(x) & np.isfinite(y) & (np.abs(x) > 0)
            rel = np.abs(x - y)[ok] / np.abs(x)[ok]
            res["gains"][f"{term}/{pa_.name}"] = {"cells": int(ok.sum()), "max_rel": float(rel.max()),
                                                  "median_rel": float(np.median(rel))}
except Exception as e:  # report, don't fail
    res["gains"]["error"] = repr(e)

Path(outp).write_text(json.dumps(res, indent=1) + "\n")
print(json.dumps(res, indent=1))
