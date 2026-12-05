# SPDX-License-Identifier: MIT
"""Read a `gemclean -multiscale-trace` file (research/speed-research-2.md, section 8).

    python tools/multiscale_trace.py <trace.jsonl> [<image-report.json>]

Prints, as JSON: whether `kappa` bounds every scale's peak change in every
sub-minor loop; how many scale searches today's activation rule ran against
a lazy exact search driven by those bounds; how often today's rule picked a
scale other than the exact best one; and per scale the loops, components and
(with the report of a run without the trace) seconds.
"""

import json
import sys


def read(path):
    with open(path, encoding="utf-8") as f:
        head = json.loads(f.readline())
        return head, [json.loads(line) for line in f]


def analyse(head, lines, report=None):
    count = len(head["scales"])
    bias, kappa = head["bias"], head["kappa"]
    out = {"scales": head["scales"], "lines": len(lines)}

    # 1. kappa bounds the change of every scale's unmasked peak.
    worst, violations, checked = 0.0, 0, 0
    before = None
    for line in lines:
        if "abs_flux" in line and before is not None and before["cycle"] == line["cycle"]:
            s = line["scale"]
            for j in range(count):
                moved = abs(abs(line["free"][j]) - abs(before["free"][j]))
                bound = kappa[s][j] * line["abs_flux"]
                if bound > 0:
                    worst = max(worst, moved / bound)
                if moved > bound * (1 + 1e-9) + 1e-300:
                    violations += 1
            checked += 1
        before = line
    out["bound"] = {"loops_checked": checked, "violations": violations, "largest_moved_over_bound": worst}

    # 2. Searches: today's rule against a lazy exact search.
    today = [0] * count
    lazy = [0] * count
    wrong_scale = 0
    stale_inactive_best = 0
    known = [0.0] * count  # the value at the last search of the scale
    slack = [float("inf")] * count  # what kappa allows it to have moved since
    loops = 0
    for i, line in enumerate(lines):
        fresh = "abs_flux" not in line  # a cycle's or stage's start: all searched
        for j in range(count):
            today[j] += line["active"][j]
        exact = [abs(line["exact"][j]) * bias[j] for j in range(count)]
        if fresh:
            for j in range(count):
                lazy[j] += 1
                known[j], slack[j] = exact[j], 0.0
        else:
            loops += 1
            s = line["scale"]
            for j in range(count):
                slack[j] += kappa[s][j] * line["abs_flux"] * bias[j]
            # The scale just cleaned first, then by upper bound while one can
            # still beat the best value found.
            order = [s] + sorted((j for j in range(count) if j != s), key=lambda j: -(known[j] + slack[j]))
            best = -1.0
            for j in order:
                if j != s and known[j] + slack[j] < best:
                    continue
                lazy[j] += 1
                known[j], slack[j] = exact[j], 0.0
                best = max(best, exact[j])
        stored = [abs(line["stored"][j]) * bias[j] if line["active"][j] else -1.0 for j in range(count)]
        pick = max(range(count), key=lambda j: (stored[j], -j))
        true = max(range(count), key=lambda j: (exact[j], -j))
        if pick != true:
            wrong_scale += 1
            if not line["active"][true]:
                stale_inactive_best += 1
    out["searches"] = {
        "sub_minor_loops": loops,
        "all_scales_every_loop": count * len(lines),
        "today": sum(today),
        "lazy_exact": sum(lazy),
        "today_per_scale": today,
        "lazy_exact_per_scale": lazy,
        "lines_where_todays_pick_is_not_the_exact_best": wrong_scale,
        "of_which_the_best_scale_was_inactive": stale_inactive_best,
    }

    # 3. Per scale: loops, pixels, components, flux.
    per = [{"scale": head["scales"][j], "loops": 0, "positions": 0, "components": 0, "abs_flux": 0.0} for j in range(count)]
    for line in lines:
        if "abs_flux" in line:
            p = per[line["scale"]]
            p["loops"] += 1
            p["positions"] += line["positions"]
            p["components"] += line["components"]
            p["abs_flux"] += line["abs_flux"]
    if report is not None:
        seconds_today = seconds_lazy = 0.0
        ms = report["multiscale"]
        ms = ms[0] if isinstance(ms, list) else ms
        for j, sc in enumerate(ms["scales"]):
            sec = sc["seconds"]
            per[j]["seconds"] = sec
            per[j]["maxima"] = sc["maxima"]
            each = sec["find_maxima"] / sc["maxima"] if sc["maxima"] else 0.0
            seconds_today += each * today[j]
            seconds_lazy += each * lazy[j]
        out["searches"]["seconds_today"] = seconds_today
        out["searches"]["seconds_lazy_exact"] = seconds_lazy
    out["per_scale"] = per
    return out


def main(argv):
    if len(argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    head, lines = read(argv[1])
    report = None
    if len(argv) > 2:
        with open(argv[2], encoding="utf-8") as f:
            report = json.load(f)
    print(json.dumps(analyse(head, lines, report), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
