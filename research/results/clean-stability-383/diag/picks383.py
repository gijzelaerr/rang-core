# SPDX-License-Identifier: MIT
"""#383 section 7, D1: the first decision where two runs of the diag build
(diag.diff, RANG_DIAG_PICKS) part, and the near ties of the reference run.

    python picks383.py REF.picks RUN.picks [RUN.picks ...] > d1.json

Line kinds (diag.diff): L cycle stage loop scale np thr level peak v:a...
(per sub-minor loop: every scale's biased value and active flag); P cycle
stage loop scale pixel value other_pixel other_value (per pick; `other` is
the best other position); E cycle stage loop scale last thr components
min_rel (loop end); X cycle stage scale peak level threshold countdown below
diverging (minor-loop exit); S cycle another threshold gain (stage end).
Discrete fields are compared; at the first difference both lines, the
margin of the decision in each run, and the inter-seed difference of the
same continuous quantity over the matching lines before it."""

import json
import sys
from collections import Counter

DISCRETE = {  # indices of discrete fields per kind (after the kind letter)
    "L": [0, 1, 2, 3, 4],
    "P": [0, 1, 2, 3, 4],
    "E": [0, 1, 2, 3, 6],
    "X": [0, 1, 2, 6, 7, 8],
    "S": [0, 1],
}
N = 4800


def read(path):
    out = []
    with open(path) as f:
        for line in f:
            t = line.split()
            out.append((t[0], t[1:]))
    return out


def key(rec):
    kind, f = rec
    k = [kind] + [f[i] for i in DISCRETE[kind]]
    if kind == "L":
        k += [v.split(":")[1] for v in f[8:]]
    return k


def xy(p):
    p = int(p)
    return [p // N, p % N]


def scale_values(f):
    return [(float(v.split(":")[0]), v.split(":")[1] == "1") for v in f[8:]]


def selection_margin(f):
    """L: the chosen scale's |biased value| against the best other active."""
    vals = scale_values(f)
    sel = int(f[3])
    best = abs(vals[sel][0])
    others = [abs(v) for i, (v, a) in enumerate(vals) if a and i != sel]
    if not others or best == 0:
        return None, None
    o = max(others)
    j = [i for i, (v, a) in enumerate(vals) if a and i != sel and abs(v) == o][0]
    return (best - o) / best, j


def pick_margin(f):
    v, o = abs(float(f[5])), float(f[7])
    return (v - o) / v if v else None


def describe(rec):
    kind, f = rec
    d = {"kind": kind, "fields": f[:8] if kind == "L" else f}
    if kind == "L":
        d["cycle"], d["stage"], d["loop"], d["scale"], d["np"] = map(int, f[:5])
        d["thr"], d["level"], d["peak"] = map(float, f[5:8])
        d["selection_margin"], d["runner_up_scale"] = selection_margin(f)
        d["biased_values"] = [v for v, _ in scale_values(f)]
    if kind == "P":
        d["pixel_yx"], d["other_yx"] = xy(f[4]), xy(f[6])
        d["pick_margin"] = pick_margin(f)
    if kind == "E":
        d["min_rel_to_threshold"] = float(f[7])
    if kind == "X":
        pk, lv = float(f[3]), float(f[4])
        d["exit_margin"] = (pk - lv) / lv if lv else None
    return d


def compare(ref, run):
    n = min(len(ref), len(run))
    rel_pick = []  # |v_run/v_ref - 1| on matching picks
    rel_thr = []
    picks_matched = 0
    for i in range(n):
        if key(ref[i]) != key(run[i]):
            prior = {
                "matching_lines": i,
                "matching_picks": picks_matched,
                "pick_value_rel_diff_max": max(rel_pick) if rel_pick else None,
                "pick_value_rel_diff_last100_max": max(rel_pick[-100:]) if rel_pick else None,
                "loop_threshold_rel_diff_max": max(rel_thr) if rel_thr else None,
            }
            return {
                "first_difference_line": i,
                "ref": describe(ref[i]),
                "run": describe(run[i]),
                "ref_previous": [describe(r) for r in ref[max(0, i - 3) : i]],
                "before": prior,
            }
        kind, f = ref[i]
        if kind == "P":
            picks_matched += 1
            a, b = float(f[5]), float(run[i][1][5])
            if a:
                rel_pick.append(abs(b / a - 1))
        if kind == "L":
            a, b = float(f[5]), float(run[i][1][5])
            if a:
                rel_thr.append(abs(b / a - 1))
    return {"first_difference_line": None, "lines": n}


def near_ties(ref, below=1e-5):
    """Decisions of the reference run whose relative margin is under `below`."""
    c = Counter()
    total = Counter()
    for kind, f in ref:
        if kind == "P":
            m = pick_margin(f)
            tag = ("pick", int(f[0]), int(f[3]))
        elif kind == "L":
            m, _ = selection_margin(f)
            tag = ("scale_selection", int(f[0]), int(f[3]))
        elif kind == "E":
            m = float(f[7])
            tag = ("loop_end_threshold", int(f[0]), int(f[3]))
        else:
            continue
        total[tag] += 1
        if m is not None and m < below:
            c[tag] += 1
    rows = [
        {"decision": t[0], "cycle": t[1], "scale_index": t[2], "count": total[t], "near_ties": c[t]}
        for t in sorted(total)
    ]
    return rows


def main(argv):
    ref = read(argv[0])
    out = {"ref": argv[0], "ref_lines": len(ref), "runs": []}
    for p in argv[1:]:
        run = read(p)
        r = compare(ref, run)
        r["path"] = p
        r["lines"] = len(run)
        out["runs"].append(r)
    out["near_ties_below_1e-5"] = near_ties(ref)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
