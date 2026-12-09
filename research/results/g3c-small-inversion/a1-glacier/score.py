# Dirty L-inf / peak with gate 3c's scorer (e2_score3c_a.dirty_linf, unchanged): full image, inner 2/3.
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])  # research/results/e2-acceptance-scripts
import e2_score3c_a as S
out = Path(sys.argv[2])
res = {}
for g, w in (("G4", "W4s"), ("G4", "W4n"), ("G6", "W6s"), ("G6", "W6n"), ("G4", "G6")):
    if w.startswith("G"):  # GeMClean against itself: name it as an oracle directory
        for p in (out / w).glob("image-*-dirty.fits"):
            q = out / "G6o" / p.name.replace("image-", "T-dirty-")
            q.parent.mkdir(exist_ok=True); q.write_bytes(p.read_bytes())
        w = "G6o"
    r = S.dirty_linf(out / g, out / w, "T", 4)
    res[f"{g}/{w}"] = {"full": r["max_over_peak"], "inner_two_thirds": r["reported"]["inner_two_thirds"],
                       "per_image": r["per_image"]}
for a, b in (("W4n", "W4s"), ("W4n", "W6n")):  # WSClean against itself
    tmp = out / f"{a}r"; tmp.mkdir(exist_ok=True)
    for p in (out / a).glob("T-dirty-*-dirty.fits"):
        (tmp / p.name.replace("T-dirty-", "image-")).write_bytes(p.read_bytes())
    r = S.dirty_linf(tmp, out / b, "T", 4)
    res[f"{a}/{b}"] = {"full": r["max_over_peak"], "inner_two_thirds": r["reported"]["inner_two_thirds"],
                       "per_image": r["per_image"]}
(out / "scores.json").write_text(json.dumps(res, indent=1))
for k, v in res.items():
    print(f"{k:10s} full {v['full']:.3g}  inner {v['inner_two_thirds']:.3g}")
