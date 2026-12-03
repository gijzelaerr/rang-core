# SPDX-License-Identifier: MIT
"""The first sub-minor loop that differs between two runs of the diagnostic build
(diag.diff), for research/selfcal-sensitivity.md: loops.py REF_DIR RUN_DIR ...

A line of loops.txt: cycle, stage, scale index, positions, threshold, (1 - 0.2) peak,
cycle level, the loop's first and last maximum, picks, first pixel, the last
maximum's position index, the smallest |maximum / threshold - 1| after a pick."""

import json
import sys
from pathlib import Path

KEYS = "cycle stage scale positions thr gain_level level start end picks first last min_rel"
KEYS = KEYS.split()
DISCRETE = ("cycle", "stage", "scale", "positions", "picks", "first")


def read(d):
    out = []
    for line in (Path(d) / "loops.txt").read_text().splitlines():
        out.append(
            {
                k: float(v) if "e" in v or "inf" in v else int(v)
                for k, v in zip(KEYS, line.split(), strict=True)
            }
        )
    return out


ref = read(sys.argv[1])
res = []
for d in sys.argv[2:]:
    run = read(d)
    rec = {"run": Path(d).name, "loops": len(run), "first_difference": None}
    for i, (a, b) in enumerate(zip(ref, run, strict=False)):
        what = [k for k in DISCRETE if a[k] != b[k]]
        if what:
            rec["first_difference"] = {
                "loop": i + 1,
                "fields": what,
                "ref": a,
                "run": b,
                "end_over_thr_minus_1": [
                    abs(a["end"]) / a["thr"] - 1,
                    abs(b["end"]) / b["thr"] - 1,
                ],
                "rel_start_difference": b["start"] / a["start"] - 1,
            }
            break
    res.append(rec)
    f = rec["first_difference"]
    if f:
        print(
            rec["run"], "loop", f["loop"], f["fields"],
            [(f[w]["cycle"], f[w]["stage"], f[w]["scale"], f[w]["positions"], f[w]["picks"], f[w]["min_rel"]) for w in ("ref", "run")],
            f["end_over_thr_minus_1"], f["rel_start_difference"],
        )  # fmt: skip
    else:
        print(rec["run"], "no discrete difference in", len(run), "loops")
print("ref ties", sum(abs(r["min_rel"]) < 1e-9 for r in ref), "of", len(ref))
Path(sys.argv[1]).with_name(f"loops-{Path(sys.argv[1]).name}.json").write_text(
    json.dumps(res, indent=1) + "\n"
)
