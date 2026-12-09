"""Dirty L-inf of gate 3c (e2_score3c_a.dirty_linf itself, unchanged) between
two arms of g3s.sh: `a` takes the place of rang's image, `b` of WSClean's (the
normalising peak is b's). python g3s_score.py DSDIR A B RADIUS_DEG OUT.json"""

import importlib.util
import json
import sys
import tempfile
from pathlib import Path

import rang  # noqa: F401  (the venv's installed rang, before e1b_score puts the tree's first)

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location(
    "e2_score3c_a", HERE.parent / "e2-acceptance-scripts" / "e2_score3c_a.py"
)
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)

d, a, b, radius, out = (
    Path(sys.argv[1]),
    sys.argv[2],
    sys.argv[3],
    float(sys.argv[4]),
    sys.argv[5],
)
S.RADIUS_DEG = radius
with tempfile.TemporaryDirectory() as tmp:
    ra, ob = Path(tmp) / "a", Path(tmp) / "b"
    ra.mkdir(), ob.mkdir()
    for c in [f"{i:04d}" for i in range(8)] + ["MFS"]:
        (ra / f"image-{c}-dirty.fits").symlink_to(d / a / f"{a}-{c}-dirty.fits")
        (ob / f"T-dirty-{c}-dirty.fits").symlink_to(d / b / f"{b}-{c}-dirty.fits")
    res = S.dirty_linf(ra, ob, "T", 8)
res.update({"a": a, "b": b, "radius_deg": radius})
Path(out).write_text(json.dumps(res, indent=1) + "\n")
print(json.dumps({"a": a, "b": b, "max": res["max_over_peak"], **res["reported"]}))
