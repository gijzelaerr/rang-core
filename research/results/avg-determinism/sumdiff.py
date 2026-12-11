# SPDX-License-Identifier: MIT
"""Leaf-by-leaf difference of two calibrate `summary.json` files.

python sumdiff.py A.json B.json OUT.json

Lists every leaf (path, a, b) that differs; leaves whose key names a time
(`seconds`, `wall`, `elapsed`, `time`, `date`, `started`, `finished`) or a
host are left out and counted."""

import json
import sys
from pathlib import Path

VOLATILE = ("seconds", "wall", "elapsed", "time", "date", "started", "finished", "host")


def leaves(v, path=()):
    if isinstance(v, dict):
        for k, x in v.items():
            yield from leaves(x, (*path, str(k)))
    elif isinstance(v, list):
        for i, x in enumerate(v):
            yield from leaves(x, (*path, str(i)))
    else:
        yield path, v


def main(argv):
    a = dict(leaves(json.loads(Path(argv[0]).read_text())))
    b = dict(leaves(json.loads(Path(argv[1]).read_text())))
    diff, skipped = [], 0
    for p in sorted(set(a) | set(b)):
        if a.get(p, "<absent>") == b.get(p, "<absent>"):
            continue
        if any(w in p[-1].lower() for w in VOLATILE):
            skipped += 1
            continue
        diff.append(["/".join(p), a.get(p, "<absent>"), b.get(p, "<absent>")])
    Path(argv[2]).write_text(
        json.dumps({"differ": diff, "volatile_left_out": skipped}, indent=1)
    )
    for d in diff:
        print(*d, sep="\t")
    print(f"{len(diff)} leaves differ; {skipped} volatile left out")


if __name__ == "__main__":
    main(sys.argv[1:])
