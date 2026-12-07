# SPDX-License-Identifier: MIT
"""Summarise the bench.json files of research/speed-v050-v060.md.

    python summarise.py DIR > summary.md

DIR holds <fixture>/<arm>-r<n>/bench.json (tools/dev_bench.py). Per fixture
and stage: median, min and max wall time per arm, the ratio to v0.5.0's
median, and the hash comparison of each arm's first run with v0.5.0's first
run (and of every repeat with its own arm's first), split into data products
(FITS, tables, MS columns) and JSON reports.
"""

import json
import statistics
import sys
from pathlib import Path

ARMS = ["v050", "main", "single", "resync-off"]


def load(root):
    out = {}
    for b in sorted(Path(root).glob("*/*/bench.json")):
        fx, run = b.parent.parent.name, b.parent.name
        arm, _, rep = run.rpartition("-r")
        out.setdefault(fx, {}).setdefault(arm, {})[int(rep)] = json.loads(b.read_text())
    return out


def diff(a, b, stage):
    """Files that differ between runs a and b in `stage`: (data, json)."""
    data, js = [], []
    ra, rb = a["stages"].get(stage), b["stages"].get(stage)
    if ra is None or rb is None:
        return None
    for key, pre in (("sha256", ""), ("ms_sha256", "ms/")):
        x, y = ra.get(key, {}), rb.get(key, {})
        for f in sorted(set(x) | set(y)):
            if x.get(f) != y.get(f):
                (js if f.endswith(".json") else data).append(pre + f)
    return data, js


def fmt(dj):
    if dj is None:
        return "-"
    data, js = dj
    if not data and not js:
        return "equal"
    parts = []
    if data:
        parts.append(f"{len(data)} data")
    if js:
        parts.append(f"{len(js)} JSON")
    return " + ".join(parts) + " differ"


def main(root):
    runs = load(root)
    for fx, arms in runs.items():
        base = arms["v050"][1]
        stages = list(base["stages"])
        present = [a for a in ARMS if a in arms]
        print(f"\n## {fx}\n")
        hdr = ["stage"]
        for a in present:
            hdr += [f"{a} s (n, min-max)"]
            if a != "v050":
                hdr += [f"{a}/v050", f"{a} vs v050 r1"]
        print("| " + " | ".join(hdr) + " |")
        print("|" + " --- |" * len(hdr))
        for stage in stages + ["total"]:
            row = [stage]
            med = {}
            for a in present:
                reps = arms[a]
                if stage == "total":
                    ts = [
                        sum(r["stages"][s]["seconds"] for s in r["stages"])
                        for r in reps.values()
                    ]
                else:
                    ts = [
                        r["stages"][stage]["seconds"]
                        for r in reps.values()
                        if stage in r["stages"]
                    ]
                med[a] = statistics.median(ts)
                row.append(f"{med[a]:.1f} ({len(ts)}, {min(ts):.0f}-{max(ts):.0f})")
                if a != "v050":
                    row.append(f"{med[a] / med['v050']:.2f}")
                    row.append(
                        "" if stage == "total" else fmt(diff(reps[1], base, stage))
                    )
            print("| " + " | ".join(row) + " |")
        print("\nSame-build repeats against their own r1:")
        for a in present:
            for n, r in sorted(arms[a].items()):
                if n == 1:
                    continue
                d = [fmt(diff(r, arms[a][1], s)) for s in r["stages"]]
                print(
                    f"- {a} r{n}: "
                    + ", ".join(f"{s} {x}" for s, x in zip(r["stages"], d))
                )
        print("\nFirst-run data products that differ from v0.5.0 r1:")
        for a in present:
            if a == "v050":
                continue
            for s in stages:
                dj = diff(arms[a][1], base, s)
                if dj and dj[0]:
                    print(f"- {a} {s}: " + ", ".join(dj[0]))
        print(
            "\nPeak RSS (GB, r1): "
            + "; ".join(
                f"{a} "
                + ", ".join(
                    f"{s} {arms[a][1]['stages'][s]['max_rss_gb']}"
                    for s in stages
                    if s in arms[a][1]["stages"]
                )
                for a in present
            )
        )
        print(
            "\nCommits: "
            + ", ".join(f"{a} {arms[a][1]['rang_commit']}" for a in present)
        )


if __name__ == "__main__":
    main(sys.argv[1])
