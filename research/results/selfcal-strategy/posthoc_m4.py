# SPDX-License-Identifier: MIT
"""POST HOC, decides nothing: the listed sources with an M3 ratio or M4 offset
outside the frozen limits, and the pixels about the M4 outlier in every arm.

    python posthoc_m4.py ROOT D_FINAL OUT.json
"""

import json
import sys
from pathlib import Path

import score as sc

root, d_final, out = sys.argv[1:]
rec = json.loads((Path(root) / "score.json").read_text())
src = {s["ra_deg"]: s for s in json.loads((Path(root) / "sources.json").read_text())["sources"]}  # fmt: skip
res = {"label": "post hoc", "outliers": {}, "pixels": {}}
ras = set()
for a, v in rec["arms"].items():
    if a == "A0":
        continue
    rows = [r for r in v["sources"] if r["offset_pix"] > 0.5]
    ras |= {r["ra_deg"] for r in rows}
    offs = sorted((r["offset_pix"] for r in v["sources"]), reverse=True)
    rats = sorted(r["ratio"] for r in v["sources"])
    res["outliers"][a] = {"offset_over_0.5": rows, "offsets_top3": offs[:3],
                          "ratios_low_high": [rats[:3], rats[-3:]]}  # fmt: skip
for ra in sorted(ras):
    s = src[ra]
    one = {"source": s}
    dirs = {a: sc.arm_dirs(root, a)[1] / "final" for a in sc.ARMS}
    dirs["D"] = Path(d_final)
    for a, d in dirs.items():
        img, h = sc.mfs(d, "image")
        x, y = map(float, sc.wcs_of(h).world_to_pixel_values(ra, s["dec_deg"]))
        px, py = sc.peak_near(img, x, y)
        cx, cy = sc.centroid(img, x, y)
        one[a] = {"listed_xy": [x, y], "peak_xy": [int(px), int(py)], "centroid_xy": [cx, cy],
                  "mJy": (img[py - 2 : py + 3, px - 2 : px + 3] * 1e3).round(3).tolist()}  # fmt: skip
    res["pixels"][str(ra)] = one
Path(out).write_text(json.dumps(res, indent=1) + "\n")
print(json.dumps(res["outliers"], indent=1))
for ra, one in res["pixels"].items():
    print(ra, one["source"])
    for a in (*sc.ARMS, "D"):
        print(a, one[a]["listed_xy"], one[a]["peak_xy"], one[a]["centroid_xy"])
        print(*one[a]["mJy"], sep="\n")
