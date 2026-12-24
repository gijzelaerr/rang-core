# SPDX-License-Identifier: MIT
"""select38.py walls|pick : section 10.1's settings search for WSClean 3.8 on the 5.2 job.

Candidates (from the 3.7/3.8 --help diff and the 3.8 changelog, search/README): T4 (3.7's
winner, the reference) and T4 + `-in-memory`. Per arm, a candidate is kept only if its wall is
at least 2 % below T4's on a valid run and its image passes section 4.2's rule against its
GeMClean pair (WN against GD, WM against GC).

    walls : print the arms whose candidate is >= 2 % faster (they need the image check)
    pick  : read search-score/compare.json if present; write W/win-<ARM>.flags and search.json
"""

import json
import sys
from pathlib import Path

W = Path("/home/gijs/rang-data/outputs/20261223-wsc38")
R = W / "g7"
CAND = {"T4": ["@shm"], "IM": ["@shm", "-in-memory"]}
PAIR = {"WN": "GD", "WM": "GC"}


def res(label, arm):
    p = R / f"search-{label}/runs/{arm}-j16-r1/result.json"
    return json.loads(p.read_text()) if p.exists() else None


def faster(arm):
    a, b = res("IM", arm), res("T4", arm)
    if not a or not b or a["rc"] or not a["valid"] or not b["valid"]:
        return False, a, b
    return a["wall_s"] <= 0.98 * b["wall_s"], a, b


def main(mode):
    if mode == "walls":
        print(" ".join(arm for arm in PAIR if faster(arm)[0]))
        return
    cmp = W / "g7/search-score/compare.json"
    pairs = json.loads(cmp.read_text())["pairs"] if cmp.exists() else {}
    out = {}
    for arm, gem in PAIR.items():
        f, a, b = faster(arm)
        img = pairs.get(f"{arm}-{gem}", {}).get("same_image")
        win = "IM" if f and img else "T4"
        out[arm] = {
            "T4_wall": b and b["wall_s"],
            "IM_wall": a and a["wall_s"],
            "IM_rc": a and a["rc"],
            "ratio": a and b and a["wall_s"] / b["wall_s"],
            "faster_by_2pc": f,
            "image": pairs.get(f"{arm}-{gem}"),
            "winner": win,
        }
        (W / f"win-{arm}.flags").write_text(" ".join(CAND[win]) + "\n")
    (W / "search.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out))


if __name__ == "__main__":
    main(sys.argv[1])
