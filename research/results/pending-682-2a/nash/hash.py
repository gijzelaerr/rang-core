# SPDX-License-Identifier: MIT
"""pending-682-2a-nash: hash.py MS RUN_DIR RC (MODEL_DATA per 50,000-row block, the times, the
report's written record) or hash.py score ROOT (the frozen rule)."""

import hashlib
import json
import re
import statistics as st
import sys
from pathlib import Path

RUNS = ("B1", "P1", "P2", "B2", "B3", "P3")


def times(p):
    t = Path(p).read_text()
    wall = re.search(r"Elapsed \(wall clock\) time.*: (.*)", t)[1].split(":")
    secs = sum(float(x) * 60**i for i, x in enumerate(reversed(wall)))
    user = float(re.search(r"User time \(seconds\): (\S+)", t)[1])
    sys_ = float(re.search(r"System time \(seconds\): (\S+)", t)[1])
    rss = int(re.search(r"Maximum resident set size \(kbytes\): (\d+)", t)[1])
    return {"wall_s": secs, "cpu_s": user + sys_, "peak_rss_gb": rss / 1e6}


def written(d):
    """The report's `written` record, wherever the report puts it."""
    for p in sorted(Path(d, "model").glob("*report*.json")):
        stack = [json.loads(p.read_text())]
        while stack:
            x = stack.pop()
            if isinstance(x, dict):
                if "mark_seconds" in x:
                    return x
                stack.extend(x.values())
            elif isinstance(x, list):
                stack.extend(x)
    return None


def one(ms, d, rc):
    from casacore.tables import table

    t = table(ms, ack=False)
    out = []
    for s in range(0, t.nrows(), 50000):
        c = t.getcol("MODEL_DATA", s, min(50000, t.nrows() - s))
        out.append(hashlib.sha256(c.tobytes()).hexdigest())
    r = {"rc": int(rc), **times(Path(d, "time.txt")), "written": written(d)}
    Path(d, "hashes.json").write_text(json.dumps(out))
    Path(d, "result.json").write_text(json.dumps(r, indent=1))


def score(root):
    R = Path(root)
    res = {n: json.loads((R / n / "result.json").read_text()) for n in RUNS}
    h = {n: json.loads((R / n / "hashes.json").read_text()) for n in RUNS}
    same = all(h[n] == h["B1"] for n in RUNS)
    b = st.median(res[n]["wall_s"] for n in ("B1", "B2", "B3"))
    p = st.median(res[n]["wall_s"] for n in ("P1", "P2", "P3"))
    keys = ("mark_seconds", "begin_seconds", "sync_seconds", "finish_seconds")
    parts = {
        k: st.median(
            res[n]["written"][k] for n in ("P1", "P2", "P3") if res[n]["written"]
        )
        for k in keys
    }
    out = {
        "model_identical": same,
        "B_median_wall_s": b,
        "P_median_wall_s": p,
        "overhead_s": p - b,
        "overhead_share": (p - b) / b,
        "bound_share": 0.02,
        "parts_median_s": parts,
        "rc": {n: r["rc"] for n, r in res.items()},
        "runs": res,
    }
    out["merges"] = (
        same and (p - b) <= 0.02 * b and all(r["rc"] == 0 for r in res.values())
    )
    (R / "score.json").write_text(json.dumps(out, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != "runs"}, indent=1))


if __name__ == "__main__":
    if sys.argv[1] == "score":
        score(sys.argv[2])
    else:
        one(*sys.argv[1:4])
