# SPDX-License-Identifier: MIT
"""Summarise a RANG_MEASURE_EMPTY_FILE log (issue #432): find_maxima calls and
wall seconds (W lines); per group (G lines) each active scale as
scale:shaped:empty:seconds, the seconds of its own convolution and scan (the
scales of a group run at once, so they overlap). The share of the empty
scales is given in scale-seconds and in convolutions."""

import json
import sys

for path in sys.argv[1:]:
    calls = wall = 0
    conv = empty = 0
    sec = sec_empty = 0.0
    per = {}
    for line in open(path):
        tag, *rest = line.split()
        if tag == "W":
            calls += 1
            wall += float(rest[0])
            continue
        for item in rest:
            s, shaped, e, t = item.split(":")
            t = float(t)
            sec += t
            if shaped == "1":
                conv += 1
                p = per.setdefault(s, [0, 0])
                p[0] += 1
                if e == "1":
                    empty += 1
                    sec_empty += t
                    p[1] += 1
    print(
        json.dumps(
            {
                "file": path,
                "find_maxima_calls": calls,
                "find_maxima_wall_s": round(wall, 2),
                "shaped_convolutions": conv,
                "empty_mask_convolutions": empty,
                "empty_share_of_convolutions": round(empty / max(conv, 1), 4),
                "scale_seconds": round(sec, 2),
                "empty_scale_seconds": round(sec_empty, 2),
                "empty_share_of_scale_seconds": round(sec_empty / max(sec, 1e-9), 4),
                "per_scale_convolutions_empty": per,
            }
        )
    )
