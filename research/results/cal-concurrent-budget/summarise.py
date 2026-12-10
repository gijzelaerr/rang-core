# SPDX-License-Identifier: MIT
"""Issue #456: peak cores (CPU s per wall s over WINDOW-second windows) and
peak resident GB of the parent, the child and their sum, from sample.py's
TSV. python3 summarise.py SAMPLES.tsv [WINDOW]"""

import sys
from pathlib import Path

rows = [
    list(map(float, line.split("\t")))
    for line in Path(sys.argv[1]).read_text().splitlines()[1:]
]
w = int(sys.argv[2]) if len(sys.argv) > 2 else 10
t, pc, pr, cc, cr, tr = zip(*rows)


def cores(cpu):
    return max(
        ((cpu[i + w] - cpu[i]) / (t[i + w] - t[i]) for i in range(len(t) - w)),
        default=0.0,
    )


both = [a + b for a, b in zip(pc, cc)]
print(
    "\t".join(
        f"{v:.2f}"
        for v in (
            cores(pc),
            cores(cc),
            cores(both),
            max(pr),
            max(cr),
            max(a + b for a, b in zip(pr, cr)),
            max(tr),
        )
    )
)
