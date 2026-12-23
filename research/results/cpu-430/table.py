# SPDX-License-Identifier: MIT
"""cpu-430: collect the runs into receipts (research/cpu-attribution-430.md 4, 6, amendment 1).

    python3 table.py T OUT_DIR     # T the run root; writes OUT_DIR/runs.json, scaling.json, attrib-*.json

Runs attrib.py on every run with a result, then medians and ranges of set S per thread
count, parallel efficiency against 4 threads (and 1 thread when P1-M exists), and the
per-component tables of the profile sets. Standard library only.
"""

import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import attrib


def med(xs):
    return round(statistics.median(xs), 1), round(min(xs), 1), round(max(xs), 1)


def main(t, out):
    t, out = Path(t), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    runs = {}
    for d in sorted(t.iterdir()):
        if not (d / "result.json").exists() or not d.name[:2] in ("P-", "P1", "S-"):
            continue
        if "." in d.name:  # invalid or failed tries, kept on record
            continue
        r = json.loads((d / "result.json").read_text())
        a = attrib.attribute(d)
        r["attrib"] = a["rows"]
        r["attrib_info"] = a["info"]
        runs[d.name] = r
        keep = {
            k: a[k]
            for k in (
                "run",
                "wall_s",
                "cpu_s",
                "cpu_user_s",
                "cpu_sys_s",
                "rows",
                "info",
            )
        }
        (out / f"attrib-{d.name}.json").write_text(json.dumps(keep, indent=1) + "\n")
    (out / "runs.json").write_text(
        json.dumps(
            {k: {x: v for x, v in r.items() if x != "attrib"} for k, r in runs.items()},
            indent=1,
        )
        + "\n"
    )
    sc = {}
    for n in (1, 4, 8, 12, 16):
        rs = [r for k, r in runs.items() if k.startswith(f"S-N{n}-") and r.get("valid")]
        if n == 1 and "P1-M" in runs:
            rs = [runs["P1-M"]]
        if not rs:
            continue
        comp = {}
        for r in rs:
            for row in r["attrib"]:
                comp.setdefault(row["component"], []).append(row["cpu_s"])
        sc[n] = {
            "runs": len(rs),
            "wall_s": med([r["wall_s"] for r in rs]),
            "cpu_s": med([r["cpu_s"] for r in rs]),
            "cpu_sys_s": med([r["cpu_sys_s"] for r in rs]),
            "peak_rss_gb": med([r["peak_rss_gb"] for r in rs]),
            "mean_cores": round(
                statistics.median(r["cpu_s"] / r["wall_s"] for r in rs), 2
            ),
            "steps_image_s": med(
                [sum(x["image"] for x in r["rounds"]) + r["final"]["image"] for r in rs]
            ),
            "steps_solve_s": med([sum(x["solve"] for x in r["rounds"]) for r in rs]),
            "steps_apply_s": med([sum(x["apply"] for x in r["rounds"]) for r in rs]),
            "predict_s": med([sum(x["predict"] or 0 for x in r["rounds"]) for r in rs]),
            "fits_equal_a14": [all(r["fits"].values()) for r in rs],
            "component_cpu_s": {k: med(v) for k, v in comp.items() if max(v) >= 5},
        }
    for base in (1, 4):
        if base in sc:
            w0 = sc[base]["wall_s"][0]
            for n, v in sc.items():
                v[f"efficiency_vs_{base}"] = round(w0 * base / (v["wall_s"][0] * n), 3)
    (out / "scaling.json").write_text(json.dumps(sc, indent=1) + "\n")
    for n, v in sc.items():
        print(
            n,
            v["wall_s"],
            v["cpu_s"],
            v["mean_cores"],
            v.get("efficiency_vs_4"),
            v.get("efficiency_vs_1"),
        )


if __name__ == "__main__":
    main(*sys.argv[1:3])
