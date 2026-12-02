# SPDX-License-Identifier: MIT
"""The first component that differs between two runs of the diagnostic build
(diag.diff, RANG_DIAG_PICKS), for research/selfcal-sensitivity.md:
picks.py OUT.json REF_DIR RUN_DIR [RUN_DIR ...]

At the first differing pick both runs' pixels and values: their values differ by the
perturbation, so |value_run / value_ref| - 1 bounds how close the two candidates were.
`swap_length`: picks until the two runs have made the same set of picks again (None:
not within 50). Runs with fewer loops or picks differ later too; only the first counts."""

import json
import sys
from pathlib import Path

N = 1536


def read(d):
    return [
        (int(p), float(v))
        for p, v in (
            line.split() for line in (Path(d) / "picks.txt").read_text().splitlines()
        )
    ]


out, ref = Path(sys.argv[1]), read(sys.argv[2])
res = []
for d in sys.argv[3:]:
    run = read(d)
    swaps = []
    i = 0
    first_lasting = None
    while i < min(len(ref), len(run)):
        if ref[i][0] == run[i][0]:
            i += 1
            continue
        # Until the same picks have been made in another order.
        k = next(
            (
                k
                for k in range(2, 51)
                if sorted(p for p, _ in ref[i : i + k])
                == sorted(p for p, _ in run[i : i + k])
            ),
            None,
        )
        (pa, va), (pb, vb) = ref[i], run[i]
        dist = ((pa % N - pb % N) ** 2 + (pa // N - pb // N) ** 2) ** 0.5
        rec = {
            "pick": i + 1,
            "ref": [pa, va],
            "run": [pb, vb],
            "relative_gap": abs(abs(vb) / abs(va) - 1),
            "distance_pixels": round(dist, 1),
            "swap_length": k,
        }
        swaps.append(rec)
        if k is None:
            first_lasting = rec
            break
        i += k
    rec = {
        "run": Path(d).name,
        "picks": [len(ref), len(run)],
        "reordered_before": len(swaps) - (first_lasting is not None),
        "first": swaps[0] if swaps else None,
        "first_lasting": first_lasting,
        "all_gaps_max": max((s["relative_gap"] for s in swaps), default=None),
    }
    res.append(rec)
    print(
        rec["run"],
        rec["picks"],
        "reordered",
        rec["reordered_before"],
        "first",
        rec["first"],
        "lasting",
        rec["first_lasting"],
    )
out.write_text(json.dumps(res, indent=1) + "\n")
