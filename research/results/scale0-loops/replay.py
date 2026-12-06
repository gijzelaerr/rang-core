# SPDX-License-Identifier: MIT
"""replay.py TRACE.jsonl: what longer scale-0 sub-minor loops could save.

Reads a `gemclean -multiscale-trace` file (tools/multiscale_trace.py reads the
same) and prints, as JSON: loops and runs of consecutive loops per scale; the
scale-0 loops followed by scale 0 in the same cycle and stage (the ceiling of
any rule that lets scale 0 go on); and the scale-0 loop ends at which the
kappa bound of research/speed-research-2.md (N4) proves, without a resync,
that no other scale's peak can have passed scale 0's (research/scale0-loops.md).
"""

import itertools
import json
import statistics
import sys


def main(path):
    with open(path) as handle:
        lines = [json.loads(line) for line in handle if line.strip()]
    kappa = lines[0]["kappa"]
    count = len(kappa)
    loops = [line for line in lines[1:] if "loop" in line]
    per = {}
    before = None
    for line in loops:
        entry = per.setdefault(line["scale"], {"loops": 0, "runs": 0, "components": 0})
        entry["loops"] += 1
        entry["components"] += line["components"]
        key = (line["cycle"], line["stage"], line["scale"])
        if key != before:
            entry["runs"] += 1
        before = key
    followed = sum(
        1
        for a, b in itertools.pairwise(loops)
        if a["scale"] == 0 == b["scale"]
        and (a["cycle"], a["stage"]) == (b["cycle"], b["stage"])
    )
    proven = {}
    for key in ("exact", "free"):
        base, flux, kept = None, 0.0, 0
        for line in lines[1:]:
            if "loop" not in line or line["scale"] != 0:
                base, flux = line[key][:], 0.0
                continue
            flux += line["abs_flux"]
            others = max(base[j] + kappa[0][j] * flux for j in range(1, count))
            if others < line["end_value"]:
                kept += 1
            else:
                base, flux = line[key][:], 0.0
        proven[key] = kept
    zero = [line for line in loops if line["scale"] == 0]
    sizes = sorted(line["components"] for line in zero)
    out = {
        "loops": len(loops),
        "per_scale": per,
        "scale0_followed_by_scale0": followed,
        "scale0_ends_proven_by_bound": proven,
        "scale0_components_per_loop": {
            "median": statistics.median(sizes),
            "p10": sizes[len(sizes) // 10],
            "p90": sizes[9 * len(sizes) // 10],
            "max": sizes[-1],
            "at_most_200": sum(s <= 200 for s in sizes),
        },
        "median_bound_over_end_value_scale1": statistics.median(
            kappa[0][1] * line["abs_flux"] / line["end_value"] for line in zero
        ),
        "median_best_other_over_end_value": statistics.median(
            max(line["exact"][1:]) / line["end_value"] for line in zero
        ),
    }
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
