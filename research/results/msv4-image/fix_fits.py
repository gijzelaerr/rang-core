"""After the report-determinism fix: the MSv2 image stage's FITS on c5 and
c6x (default, multiscale, unitw) equal the base 0f3b0cb8 extension's byte for byte."""
import json, os, sys
from pathlib import Path
sys.path.insert(0, r"C:/Users/gijsm/Worktrees/rang/msv4-image/research/results/msv4-image")
import msv4_image as h
root = Path(r"D:/rang/outputs/20261130-msv4-image"); work = root / "fixcheck"
base = dict(os.environ, PYTHONPATH=str(root / "base" / "python"))
out = {}
for case in ("c5", "c6x"):
    for arm in ("default", "multiscale", "unitw"):
        data, extra = ("", "") if arm == "default" else h.option_arms(case)[arm]
        c = work / f"{case}-{arm}.yaml"; c.parent.mkdir(parents=True, exist_ok=True)
        c.write_text(h.image_text(case, data=data, extra=extra))
        a = h.fresh(h.paths(root)[case][0], work / "branch" / arm / f"{case}.ms")
        b = h.fresh(h.paths(root)[case][0], work / "base" / arm / f"{case}.ms")
        ra, rb = h.run_cli(None, "image", c, a)[0], h.run_cli(base, "image", c, b)[0]
        same = ra == 0 and rb == 0 and h._bytes_of(a) == h._bytes_of(b) and bool(h._bytes_of(a))
        out[f"{case}/{arm}"] = {"rc": [ra, rb], "fits_identical": same}
        print(case, arm, same, flush=True)
(root / "fixcheck" / "fix-fits.json").write_text(json.dumps(out, indent=1))
