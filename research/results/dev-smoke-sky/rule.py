# SPDX-License-Identifier: MIT
"""Section 9's rule on score.py's files, and post hoc where the differences sit:
rule.py SCRATCH OUT.json (reads score-final.json, score-image.json, final/, image/)"""

import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits
from astropy.wcs import WCS

S = Path(sys.argv[1])
ref = Path(__file__).resolve().parents[1] / "dev-smoke-source/score.json"
peaks = json.loads(ref.read_text())["positions_ra_dec_mjy"]
res = {}
for kind in ("final", "image"):
    rec = json.loads((S / f"score-{kind}.json").read_text())
    runs = {r["dir"]: r for r in rec["runs"]}
    off = runs["off"]
    seeds = [r for d, r in runs.items() if d.startswith("G_")]
    net = np.array([r["net"] for r in seeds])
    src = np.array([r["net_source_region"] for r in seeds])
    rest = np.array([r["restored_max_diff_over_sigma"] for r in seeds])
    sd = float(net.std(ddof=1) / off["net"])
    ok = bool((rest <= 1).all())
    with fits.open(S / kind / "off/image-MFS-image.fits") as h:
        i0, w = np.squeeze(h[0].data).astype(float), WCS(h[0].header).celestial
    d0 = np.squeeze(fits.getdata(S / kind / "off/image-MFS-dirty.fits")).astype(float)
    xy = [
        [round(float(q)) for q in w.world_to_pixel_values(ra, dec)]
        for ra, dec, _ in peaks
    ]
    sig, post = rec["sigma_mad_report"], []
    for r in seeds:
        i = np.squeeze(fits.getdata(S / kind / r["dir"] / "image-MFS-image.fits"))
        d = np.squeeze(fits.getdata(S / kind / r["dir"] / "image-MFS-dirty.fits"))
        diff = abs(i - i0)
        y, x = np.unravel_index(diff.argmax(), diff.shape)
        post.append(
            {
                "max_at_yx": [int(y), int(x)],
                "max_in_source_region": r["restored_max_diff_in_source_region"],
                "off_image_there_sigma": round(float(i0[y, x] / sig), 1),
                "pixels_over_1_sigma": int((diff > sig).sum()),
                "rms_diff_sigma": round(r["restored_rms_diff_over_sigma"], 4),
                "sources_max_rel_peak": max(
                    float(abs(i[y, x] / i0[y, x] - 1)) for x, y in xy
                ),
                "dirty_max_diff_sigma": float(abs(d - d0).max() / sig),
            }
        )
    res[kind] = {
        "sigma_mjy": sig * 1e3,
        "S_off": off["net"],
        "controls_identical": len(
            {runs[k]["model_sha256"] for k in ("off", "off-again", "unit")}
        )
        == 1,
        "S_sd_rel": sd,
        "S_max_abs_rel": float(abs(net / off["net"] - 1).max()),
        "source_region_sd_rel": float(src.std(ddof=1) / off["net_source_region"]),
        "restored_max": sorted(round(float(x), 3) for x in rest),
        "verdict": "insensitive"
        if sd <= 1e-3 and ok
        else "usable"
        if sd <= 1e-2 and ok
        else "not usable",
        "post_hoc": post,
    }
Path(sys.argv[2]).write_text(json.dumps(res, indent=1) + "\n")
for k, v in res.items():
    print(k, {a: b for a, b in v.items() if a != "post_hoc"})
    for p in v["post_hoc"]:
        print("  ", p)
