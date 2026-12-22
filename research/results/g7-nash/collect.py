# SPDX-License-Identifier: MIT
"""collect.py RUNS_DIR OUT.json : the tables of research/g7-nash.md section 6 from every run's
result.json. Valid runs only for medians; every run is listed. Ratio WSClean / GeMClean of the
medians, range [min W / max G, max W / min G]; "faster" only when the wall ranges do not overlap."""

import json
import statistics as st
import sys
from pathlib import Path

PAIRS = (("GD", "WN"), ("GC", "WM"))


def main():
    runs = [
        json.loads(p.read_text())
        for p in sorted(Path(sys.argv[1]).glob("*/result.json"))
    ]
    cells = {}
    for r in runs:
        r["cpu_user_sys_s"] = float(r["time_v"].get("user_s", 0)) + float(
            r["time_v"].get("sys_s", 0)
        )
        if r["valid"]:
            cells.setdefault(f"{r['arm']}-j{r['j']}", []).append(r)
    summ = {}
    print(
        "| arm | -j | runs | wall s, median (range) | CPU s (measure.py), median | CPU/wall | peak RSS GB, median (range) | major cycles | neighbour cores, mean (max p95) |"
    )
    print("| --- | ---: | ---: | --- | ---: | ---: | --- | --- | --- |")
    for key in sorted(cells, key=lambda k: (-int(k.split("-j")[1]), k)):
        rs = cells[key]
        w = [r["wall_s"] for r in rs]
        c = [r["cpu_s"] for r in rs]
        m = [r["peak_rss_gb"] for r in rs]
        ph = {}
        for k in rs[0]["phases"]:
            v = [r["phases"].get(k) for r in rs]
            if all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v):
                med = st.median(v)
                ph[k] = round(med, 2) if abs(med) >= 0.01 else med
            else:
                ph[k] = sorted({json.dumps(x) for x in v})
        s = {
            "runs": [r["name"] for r in rs],
            "wall": [st.median(w), min(w), max(w)],
            "cpu": [st.median(c), min(c), max(c)],
            "rss": [st.median(m), min(m), max(m)],
            "neighbour_mean": [r["neighbour_mean"] for r in rs],
            "neighbour_p95_max": max(r["neighbour_p95"] for r in rs),
            "model_sha256": sorted({r["sha256"].get("model", "-") for r in rs}),
            "phases_median": ph,
        }
        summ[key] = s
        arm, j = key.split("-j")
        cyc = sorted({str(r["phases"].get("major_cycles")) for r in rs})
        print(
            f"| {arm} | {j} | {len(rs)} | {s['wall'][0]:.1f} ({s['wall'][1]:.1f}-{s['wall'][2]:.1f}) "
            f"| {s['cpu'][0]:.0f} | {s['cpu'][0] / s['wall'][0]:.2f} "
            f"| {s['rss'][0]:.2f} ({s['rss'][1]:.2f}-{s['rss'][2]:.2f}) | {', '.join(cyc)} "
            f"| {max(s['neighbour_mean']):.2f} ({s['neighbour_p95_max']:.2f}) |"
        )
    print()
    print(
        "| pair | -j | wall W/G [range] | wording | CPU W/G [range] | peak RSS W/G [range] |"
    )
    print("| --- | ---: | --- | --- | --- | --- |")
    ratios = {}
    for g, wsc in PAIRS:
        for j in (16, 1):
            a, b = summ.get(f"{g}-j{j}"), summ.get(f"{wsc}-j{j}")
            if not a or not b:
                continue
            row = {}
            for k in ("wall", "cpu", "rss"):
                row[k] = [b[k][0] / a[k][0], b[k][1] / a[k][2], b[k][2] / a[k][1]]
            if a["wall"][2] < b["wall"][1]:
                row["wording"] = "GeMClean faster"
            elif b["wall"][2] < a["wall"][1]:
                row["wording"] = "WSClean faster"
            else:
                row["wording"] = "level"
            ratios[f"{wsc}/{g}-j{j}"] = row
            f = lambda x: f"{x[0]:.3f} [{x[1]:.3f}, {x[2]:.3f}]"
            print(
                f"| {wsc}/{g} | {j} | {f(row['wall'])} | {row['wording']} | {f(row['cpu'])} | {f(row['rss'])} |"
            )
    print()
    print("Phases, medians (s):")
    for key, s in summ.items():
        print(
            f"- {key}: " + ", ".join(f"{k} {v}" for k, v in s["phases_median"].items())
        )
    allruns = [
        {
            k: r[k]
            for k in (
                "name",
                "rc",
                "valid",
                "wall_s",
                "cpu_s",
                "peak_rss_gb",
                "neighbour_mean",
                "neighbour_p95",
                "started",
                "sha256",
                "time_v",
                "phases",
            )
        }
        for r in runs
    ]
    Path(sys.argv[2]).write_text(
        json.dumps({"cells": summ, "ratios": ratios, "runs": allruns}, indent=1) + "\n"
    )


if __name__ == "__main__":
    main()
