# SPDX-License-Identifier: MIT
"""caracal-compare-430 amendment 15: runs.json from the chain's receipts (standard library).

    python collect.py RECEIPTS_DIR FAIR_RUNS_JSON OUT.json

RECEIPTS_DIR holds rN[-120][b|c]/ as chain.sh copied them; FAIR_RUNS_JSON is a JSON list of
amendment 14's nine result.json. Medians and ranges as 15.4 and 15.5 say, over valid runs.
"""

import json
import sys
from pathlib import Path
from statistics import median


def spread(v):
    return {"median": median(v), "min": min(v), "max": max(v), "n": len(v)}


def main(rec, fair_json, out):
    runs = []
    for d in sorted(p for p in Path(rec).glob("r*") if (p / "result.json").exists()):
        r = json.loads((d / "result.json").read_text())
        ev = json.loads((d / "evidence.json").read_text())
        cal = [c for c in ev["cabs"] if c["cab"].startswith("calibrate")]
        img = [c for c in ev["cabs"] if c["cab"].startswith("image")]
        st = r["steps"]
        runs.append(
            {
                **{k: r[k] for k in ("name", "started", "rc", "wall_s", "cpu_s")},
                "peak_rss_gb": r["peak_rss_gb"],
                "neighbour_mean": r["neighbour_mean"],
                "neighbour_p95": r["neighbour_p95"],
                "valid": r["rc"] == 0 and r["neighbour_mean"] <= 4.0 and ev["threaded"],
                "steps": st,
                "all_steps_s": round(sum(st.values()), 1),
                "cubical_s": round(sum(c["wall_s"] for c in cal), 1),
                "wsclean_s": round(sum(c["wall_s"] for c in img), 1),
                "evidence": ev,
            }
        )
    ok = [r for r in runs if r["valid"]]
    keys = ("wall_s", "cpu_s", "peak_rss_gb", "all_steps_s", "cubical_s", "wsclean_s")
    res = {
        "runs": runs,
        "K": {k: spread([r[k] for r in ok]) for k in keys} if ok else None,
    }
    fair = json.loads(Path(fair_json).read_text())
    for arm in "QWV":
        w = [f["wall_s"] for f in fair if f["name"].endswith("-" + arm)]
        res[arm] = spread(w)
        if ok:
            k = res["K"]["wall_s"]
            res["K/" + arm] = {
                "median": round(k["median"] / median(w), 2),
                "min": round(k["min"] / max(w), 2),
                "max": round(k["max"] / min(w), 2),
            }
    Path(out).write_text(json.dumps(res, indent=1) + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:4])
