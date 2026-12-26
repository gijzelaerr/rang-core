# SPDX-License-Identifier: MIT
"""fast-subminor-674 amendment 1: one check pair on merged main 9a7c0288. fast-subminor-depth's
fsd.py, unchanged, with its run root, venv, commit and runs replaced. Commands: prep, run NAME,
done NAME, check (the frozen acceptance range)."""

import json
import os
import sys
from pathlib import Path

O = Path("/home/gijs/rang-data/outputs")
R = O / "20261226-r3m"
T = Path(os.environ.get("FSD9A7_T", R / "uhf"))
os.environ["FSD_T"] = str(T)  # read by fsd.py at import: T and PRISTINE
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "fast-subminor-depth"))
import fsd

fsd.V = R / "venv-M9a7"
fsd.MAIN = "9a7c0288"
fsd.RUNS = ["R-1", "RF-1"]

# Amendment 1's range: [min - spread, max + spread] of the three pairs at c5f9e261.
RANGE = {
    "wall_s": (0.7865, 0.8054),
    "cpu_s": (0.6824, 0.6854),
    "deconvolution_cpu_s": (0.1994, 0.2093),
}
OLD = O / "20261226-fsd674"


def check():
    r, f = (json.loads((T / n / "result.json").read_text()) for n in ("R-1", "RF-1"))
    out = {"ratios": {}, "inside": {}}
    for k, (lo, hi) in RANGE.items():
        v = f[k] / r[k]
        out["ratios"][k] = v
        out["inside"][k] = lo <= v <= hi
    # fsd.score's genuine-stop test (last cycle's own stop), and no run without images
    ims = [x.get("images") or {} for x in (r, f)]
    out["threshold_stops"] = all(ims) and all(
        im["last_cycle_stop"] == "Threshold" for d in ims for im in d.values()
    )
    out["rc"] = [r.get("rc"), f.get("rc")]
    out["stands"] = (
        all(out["inside"].values()) and out["threshold_stops"] and out["rc"] == [0, 0]
    )
    out["neighbour"] = {
        n: [x.get("neighbour_mean"), x.get("neighbour_p95")]
        for n, x in (("R-1", r), ("RF-1", f))
    }
    # reported, not gated: FITS identity with c5f9e261's R-1 and RF-1
    import hashlib

    def hashes(d):
        h = {}
        for p in sorted(d.rglob("*.fits")):
            h[str(p.relative_to(d))] = hashlib.sha256(p.read_bytes()).hexdigest()
        return h

    for n in ("R-1", "RF-1"):
        a, b = hashes(T / n), hashes(OLD / n)
        common = sorted(set(a) & set(b))
        out[f"{n}_fits"] = {
            "files": len(common),
            "identical": sum(a[k] == b[k] for k in common),
            "only_new": len(set(a) - set(b)),
            "only_old": len(set(b) - set(a)),
        }
    (T / "check.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out))


if __name__ == "__main__":
    what, args = sys.argv[1], sys.argv[2:]
    if what == "prep":
        fsd.prep()
    elif what == "run":
        fsd.run(args[0])
    elif what == "done":
        sys.exit(0 if fsd.done(args[0]) else 1)
    elif what == "check":
        check()
    else:
        sys.exit(__doc__)
