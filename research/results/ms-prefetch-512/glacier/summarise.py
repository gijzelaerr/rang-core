# SPDX-License-Identifier: MIT
"""Summarise a run.py record file: python summarise.py RECORDS.jsonl"""

import json
import statistics
import sys

with open(sys.argv[1]) as f:
    recs = [json.loads(line) for line in f]
ref = {}
for r in recs:
    if r["rep"] == 1 and r["mode"] not in ref:
        ref[r["mode"]] = r["fits"]
for mode in sorted({r["mode"] for r in recs}):
    for arm in dict.fromkeys(r["arm"] for r in recs):
        rows = [r for r in recs if r["mode"] == mode and r["arm"] == arm]
        if not rows:
            continue
        equal = [
            r["rc"] == 0 and len(r["fits"]) > 0 and r["fits"] == ref[mode] for r in rows
        ]
        comp = [round(r["multiscale_seconds"]["components"], 2) for r in rows]
        pos = [round(r["multiscale_seconds"]["positions"], 3) for r in rows]
        clean = [round(r["seconds"]["clean"], 2) for r in rows]
        wall = [round(r["seconds"]["wall"], 2) for r in rows]
        print(
            f"{mode} {arm}: FITS equal to the first run's {equal} ({len(rows[0]['fits'])} files), "
            f"components {rows[0]['components']}, loops {rows[0]['sub_minor_loops']}, "
            f"positions {rows[0]['positions']}; components s {comp} "
            f"(median {statistics.median(comp)}), positions s {pos}, "
            f"clean s {clean} (median {statistics.median(clean)}), "
            f"wall s {wall} (median {statistics.median(wall)})"
        )
