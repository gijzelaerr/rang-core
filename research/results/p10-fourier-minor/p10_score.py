"""Score P10 against the frozen tolerance (research/p10-fourier-minor.md 4;
P2's criteria, research/run-speed.md 7; a copy of run-speed's p2_score.py):
p10_score.py OFF_DIR ON_DIR [NAME] -> JSON on stdout."""
import json, sys
from pathlib import Path
import numpy as np
from astropy.io import fits

ref, new = Path(sys.argv[1]), Path(sys.argv[2])
name = sys.argv[3] if len(sys.argv) > 3 else "img"
def rep(d): return json.loads((d / f"{name}-report.json").read_text())
def img(d, k): return fits.getdata(d / f"{name}-MFS-{k}.fits").astype(np.float64)
ra, rb = rep(ref), rep(new)
sigma = ra["run"]["residual_mad_sigma"]
dmax = float(np.nanmax(np.abs(img(ref, "image") - img(new, "image"))))
fa, fb = float(np.nansum(img(ref, "model"))), float(np.nansum(img(new, "model")))
ca, cb = ra["run"]["components"], rb["run"]["components"]
ma, mb = ra["run"]["major_cycles"], rb["run"]["major_cycles"]
sa = ra["run"]["seconds"]["minor"] + ra["run"]["seconds"]["resync"]
sb = rb["run"]["seconds"]["minor"] + rb["run"]["seconds"]["resync"]
out = {
    "restored_mfs_max_abs_diff": dmax, "bound_sigma_mad": sigma, "c1": dmax <= sigma,
    "mfs_model_flux": [fa, fb], "rel_flux": abs(fb - fa) / abs(fa), "c2": abs(fb - fa) <= 1e-3 * abs(fa),
    "components": [ca, cb], "major_cycles": [ma, mb],
    "c3": abs(cb - ca) <= 0.02 * ca and ma == mb,
    "minor_plus_resync": [sa, sb], "c4": sb <= 0.9 * sa,
    "minor": [ra["run"]["seconds"]["minor"], rb["run"]["seconds"]["minor"]],
    "resync": [ra["run"]["seconds"]["resync"], rb["run"]["seconds"]["resync"]],
    "wall": [ra["seconds"]["wall"], rb["seconds"]["wall"]],
}
out["pass"] = all(out[k] for k in ("c1", "c2", "c3", "c4"))
print(json.dumps(out, indent=1))
