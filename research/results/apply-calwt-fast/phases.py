# SPDX-License-Identifier: MIT
"""Summarise probe/<arm>/phases.json (probe.py) and apply.time per arm.

    python phases.py <run root>/probe > phases.log

Wall s (thread CPU s for `compute`): the apply command (/usr/bin/time), the
reads of WEIGHT and WEIGHT_SPECTRUM (wherever they ran), the chunk compute
on the worker thread, `_correct`, the calwt parts in it (`_weight_scale`
and, of that, the kernel; `_reset_weights`; the WEIGHT median), the
correction kernel itself, the MS writes, `_correct`'s group counts (groups,
of which hold every row of their chunk) and peak RSS (GiB).
"""

import json
import re
import sys
from pathlib import Path


def part(parts, pred, i=1):
    return sum(v[i] for k, v in parts.items() if pred(k.split("/")))


def last(name):
    return lambda k: k[-1] == name


def main(root):
    print(
        "arm | apply wall | WEIGHT read | WEIGHT_SPECTRUM read | compute | correct | "
        "weight_scale | of which kernel | reset_weights | median | correction kernel | "
        "MS writes | groups (whole) | peak RSS GiB"
    )
    for d in sorted(Path(root).iterdir()):
        f = d / "phases.json"
        if not f.exists():
            continue
        j = json.loads(f.read_text())
        p, g = j["parts"], j["correct"]
        t = (d / "apply.time").read_text()
        wall = re.search(r"Elapsed \(wall clock\) time .*: (\S+)", t).group(1)
        m, s = wall.split(":")[-2:]
        wall = int(m) * 60 + float(s)
        rss = int(re.search(r"Maximum resident set size \(kbytes\): (\d+)", t).group(1))
        cols = (
            wall,
            part(p, last("wb.read[WEIGHT]")),
            part(p, last("wb.read[WEIGHT_SPECTRUM]")),
            part(p, last("compute_chunk")),
            part(p, last("correct")),
            part(p, last("weight_scale")),
            part(p, lambda k: k[-1] == "cal_apply" and "weight_scale" in k),
            part(p, last("reset_weights")),
            part(p, last("median")),
            part(p, lambda k: k[-1] == "cal_apply" and "weight_scale" not in k),
            part(p, lambda k: k[-1].startswith("wb.write")),
        )
        print(
            d.name,
            *(f"{x:.2f}" for x in cols),
            f"{g['groups']} ({g['whole']})",
            f"{rss / 2**20:.2f}",
            sep=" | ",
        )


if __name__ == "__main__":
    main(sys.argv[1])
