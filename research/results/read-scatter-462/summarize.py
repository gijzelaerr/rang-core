# SPDX-License-Identifier: MIT
"""Summarise `read_bench.py` output (issue #462).

`python summarize.py <read_bench.json>`: per pattern and arm, the median and
the range of the warm runs' wall, user and system seconds (all pairs pooled,
cold runs left out), and whether every run of both arms hashed the same.
"""

import json
import statistics
import sys


def main(argv):
    with open(argv[1], encoding="utf-8") as fh:
        data = json.load(fh)
    rows = {}
    for run in data["runs"]:
        for name, v in run["patterns"].items():
            for w in v["warm_runs"]:
                rows.setdefault((name, run["arm"]), []).append(w)
    print(f"identical: {data['identical']}")
    print("| pattern | arm | n | wall median (min-max) | user median | sys median |")
    print("| --- | --- | ---: | ---: | ---: | ---: |")
    for (name, arm), ws in rows.items():
        wall = [w["wall"] for w in ws]
        med = {k: statistics.median(w[k] for w in ws) for k in ("wall", "user", "sys")}
        print(
            f"| {name} | {arm} | {len(ws)} | {med['wall']:.3f} "
            f"({min(wall):.3f}-{max(wall):.3f}) | {med['user']:.3f} | "
            f"{med['sys']:.3f} |"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
