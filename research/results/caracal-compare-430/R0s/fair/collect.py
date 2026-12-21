"""Compact receipts of the fair rerun (amendment 14): `collect.py RECEIPTS_DIR SEARCH_JSON OUT`.

Reads the run root's receipts/ (measure.json, result.json, provenance.json per run) and writes
one JSON without the per-second samples, with the medians, ranges and ratios of 14.8.
"""

import json
import statistics as st
import sys
from pathlib import Path

ARMS = {"Q": "Q", "W": "R-wheel", "V": "R-v3"}


def main(root, search, out):
    root = Path(root)
    runs, fits = {}, {}
    for d in sorted(root.glob("r[123]-[QWV]")):
        m = json.loads((d / "measure.json").read_text())
        m["n_samples"] = len(m.pop("samples", []))
        r = json.loads((d / "result.json").read_text())
        p = json.loads((d / "provenance.json").read_text())
        if "fits_sha256" in r:
            fits[d.name] = r.pop("fits_sha256")
        runs[d.name] = {"measure": m, "result": r, "provenance": p}
    table = {}
    for a, name in ARMS.items():
        rs = [runs[f"r{i}-{a}"]["measure"] for i in (1, 2, 3)]
        t = {}
        for k in ("wall_s", "cpu_s", "peak_rss_gb", "neighbour_cores_mean"):
            v = [r[k] for r in rs]
            t[k] = {"runs": v, "median": st.median(v), "min": min(v), "max": max(v)}
        t["mean_cores"] = t["cpu_s"]["median"] / t["wall_s"]["median"]
        table[name] = t
    ratios = {}
    for n in ("R-wheel", "R-v3"):
        ratios[f"Q/{n}"] = {
            k: {
                "of_medians": table["Q"][k]["median"] / table[n][k]["median"],
                "low": table["Q"][k]["min"] / table[n][k]["max"],
                "high": table["Q"][k]["max"] / table[n][k]["min"],
            }
            for k in ("wall_s", "cpu_s", "peak_rss_gb")
        }
    first = next(iter(fits.values()))
    doc = {
        "table": table,
        "ratios": ratios,
        "fits": {"n": len(first), "identical_in": sorted(k for k, v in fits.items() if v == first), "sha256": first},
        "all_runs_with_fits": sorted(fits),
        "runs": runs,
    }
    Path(out).write_text(json.dumps(doc, indent=1) + "\n", newline="\n")
    s = json.loads(Path(search).read_text())
    Path(out).with_name("search.json").write_text(json.dumps(s, indent=1) + "\n", newline="\n")
    print(json.dumps({"ratios": ratios, "fits": doc["fits"]["identical_in"], "n": len(first)}, indent=1))
    for n, t in table.items():
        print(n, {k: v for k, v in t.items()})


if __name__ == "__main__":
    main(*sys.argv[1:])
