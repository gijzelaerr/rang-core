# SPDX-License-Identifier: MIT
"""recheck-548: gate 3a cells after #548 against the host-185-167 read.

    python compare.py OLD_DIR NEW_DIR OUT.json

OLD_DIR and NEW_DIR hold sband185.py outputs (S0-scanN.json, S1-scanN.json,
a1/scanN.json). Per file and arm: cells differ, rang only, Tricolour only, and
per differing baseline the cells and first differing step, old and new; also
whether the float64 control (byte-identical by #548's design) is unchanged.
"""

import json
import sys
from pathlib import Path


def bl_table(d, arm):
    out = {}
    for b in d.get("baselines_differ", []):
        a = b.get(arm)
        if a and a.get("cells_differ", 0):
            out[f"m{b['a1']:03d}-m{b['a2']:03d}"] = {
                "cells": a["cells_differ"],
                "rang_only": a["rang_only"],
                "tricolour_only": a["tricolour_only"],
                "first_step": a.get("first_step_differ"),
            }
    return out


def main():
    old_dir, new_dir, out = map(Path, sys.argv[1:4])
    rows = []
    for new in sorted(new_dir.glob("*.json")):
        old = old_dir / new.name
        if not old.exists():
            continue
        o, n = json.loads(old.read_text()), json.loads(new.read_text())
        row = {"file": new.name, "scan": n["scan"]}
        for arm in ("float64", "complex64"):
            row[arm] = {
                "old": o["arms"][arm],
                "new": n["arms"][arm],
                "old_baselines": bl_table(o, arm),
                "new_baselines": bl_table(n, arm),
            }
        row["float64_unchanged"] = (
            o["arms"]["float64"] == n["arms"]["float64"]
            and o["flagged"]["float64"] == n["flagged"]["float64"]
            and o["flagged"]["tricolour"] == n["flagged"]["tricolour"]
        )
        row["flagged"] = {"old": o["flagged"], "new": n["flagged"]}
        rows.append(row)
    tot = {}
    for arm in ("float64", "complex64"):
        for when in ("old", "new"):
            tot[f"{arm}_{when}"] = {
                k: sum(r[arm][when][k] for r in rows)
                for k in ("cells_differ", "rang_only", "tricolour_only")
            }
    res = {"totals": tot, "float64_unchanged_all": all(r["float64_unchanged"] for r in rows), "scans": rows}
    out.write_text(json.dumps(res, indent=1))
    print(json.dumps(tot), "float64 unchanged:", res["float64_unchanged_all"])
    for r in rows:
        c = r["complex64"]
        if c["old"]["cells_differ"] or c["new"]["cells_differ"]:
            print(r["file"], "c64 old", c["old"]["cells_differ"], "new", c["new"]["cells_differ"],
                  c["new_baselines"])


if __name__ == "__main__":
    main()
