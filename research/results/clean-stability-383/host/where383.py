# SPDX-License-Identifier: MIT
"""#383: where the std map of `rang-core stability` is large, against the
base restored image's brightness (python where383.py DIR K)."""
import json, sys
from pathlib import Path
import numpy as np
from astropy.io import fits
from scipy import ndimage

def plane(p):
    with fits.open(p) as h:
        d = np.asarray(h[0].data, dtype=np.float64)
    return d.reshape(d.shape[-2:])

d, k = Path(sys.argv[1]), int(sys.argv[2])
std = plane(d / "stability-std.fits")
r0 = plane(d / "run-0-MFS-image.fits")
res = plane(d / "run-0-MFS-residual.fits")
s = 1.4826 * np.median(np.abs(res - np.median(res)))
peak = np.unravel_index(np.nanargmax(r0), r0.shape)
out = {"sigma_mad": s, "restored_peak": float(r0[peak]), "peak_pixel": [int(peak[0]), int(peak[1])]}
order = np.argsort(std, axis=None)[::-1][:20]
top = []
for i in order:
    y, x = np.unravel_index(i, std.shape)
    top.append({"pixel": [int(y), int(x)], "std_sigma": float(std[y, x] / s),
                "restored_sigma": float(r0[y, x] / s),
                "dist_to_peak_px": float(np.hypot(y - peak[0], x - peak[1]))})
out["top20"] = top
snr = r0 / s
bins = [-np.inf, 5, 20, 100, 1000, np.inf]
rows = []
for lo, hi in zip(bins[:-1], bins[1:]):
    m = (snr >= lo) & (snr < hi)
    if m.any():
        rows.append({"restored_sigma_bin": [lo if np.isfinite(lo) else None, hi if np.isfinite(hi) else None],
                     "pixels": int(m.sum()), "std_median_sigma": float(np.median(std[m]) / s),
                     "std_p99_sigma": float(np.percentile(std[m], 99) / s),
                     "std_max_sigma": float(std[m].max() / s),
                     "share_of_std_power": float((std[m] ** 2).sum() / (std ** 2).sum())})
out["by_brightness"] = rows
lab, n = ndimage.label(std > s)
out["pixels_std_above_1_sigma"] = int((std > s).sum())
out["islands_std_above_1_sigma"] = int(n)
print(json.dumps(out, indent=1))
