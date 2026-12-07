# SPDX-License-Identifier: MIT
"""flux-gap-65 section 5: one arm's final images against #65's scored numbers.

    python repro.py R|O PRE OUT.json

Q2 robust rms, the peak within 1 deg and the per-source M0 flux of S23 against
#65's `final-vs-Ows.json` (R: flux_R, O: flux_O; arm O there is O-ws = O*).
"""

import json
import sys
from pathlib import Path

import numpy as np

H = Path(__file__).resolve().parent
sys.path.insert(0, str(H.parent / "selfcal-caracal-65"))
import score

arm, pre, out = sys.argv[1:4]
ref = json.loads(
    (H.parent / "selfcal-caracal-65/runs/score/cut1/final-vs-Ows.json").read_text()
)
q2 = score.rms(f"{pre}-MFS-residual.fits", 1.0)["robust"]
d, hd = score._image(f"{pre}-MFS-image.fits")
peak = float(np.nanmax(d[score._radius_mask(d, hd, 1.0)]))
key = "flux_R" if arm == "R" else "flux_O"
rows = []
for s in ref["sources"]:
    if s["used"]:
        f, _ = score.aperture_flux(d, hd, s["ra"], s["dec"])
        rows.append({"ra": s["ra"], "dec": s["dec"], "flux": f, "flux_65": s[key]})
diff = np.array([r["flux"] - r["flux_65"] for r in rows])
rel = np.abs(diff) / np.abs([r["flux_65"] for r in rows])
q2_65, peak_65 = ref[arm]["q2_robust_rms"], ref[arm]["peak"]
scatter = float(1.4826 * np.median(np.abs(diff - np.median(diff))))
res = {
    "arm": arm,
    "pre": pre,
    "q2": q2,
    "q2_65": q2_65,
    "q2_rel": q2 / q2_65 - 1,
    "peak": peak,
    "peak_65": peak_65,
    "peak_rel": peak / peak_65 - 1,
    "flux_diff_robust_scatter_jy": scatter,
    "flux_diff_median_jy": float(np.median(diff)),
    "flux_max_rel": float(rel.max()),
    "reproduced": bool(
        abs(q2 / q2_65 - 1) <= 0.01
        and abs(peak / peak_65 - 1) <= 0.01
        and scatter <= 56e-6
    ),
    "exact": bool(rel.max() <= 1e-6),
    "rows": rows,
}
Path(out).write_text(json.dumps(res, indent=1))
print(json.dumps({k: v for k, v in res.items() if k != "rows"}))
