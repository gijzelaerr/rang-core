# SPDX-License-Identifier: MIT
"""The `_stable` view (tools/dev_bench.py) of a main and a branch arm's
summary.json, with the two worktree paths and the extension binary's hash
(`gemclean_sha256`) normalised, compared; prints the remaining differences.
Usage (from a checkout): python recheck.py <main arm dir> <branch arm dir>."""

import json
import sys
from pathlib import Path

sys.path.insert(0, "tools")
from dev_bench import _stable

M, B = Path(sys.argv[1]), Path(sys.argv[2])
MAIN_WT, BRANCH_WT = "writer-spans-main", "writer-spans"


def view(arm, stage):
    data = json.loads((arm / "run" / stage / "summary.json").read_text())
    text = json.dumps(_stable(data, str(arm)), sort_keys=True)
    text = text.replace(f"/Worktrees/rang/{MAIN_WT}/", f"/Worktrees/rang/{BRANCH_WT}/")
    return json.loads(text)


def drop(value, key):
    if isinstance(value, dict):
        return {k: drop(v, key) for k, v in value.items() if k != key}
    if isinstance(value, list):
        return [drop(v, key) for v in value]
    return value


def diff(a, b, path=""):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            yield from diff(a.get(k), b.get(k), f"{path}/{k}")
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            yield from diff(x, y, f"{path}[{i}]")
    elif a != b:
        yield f"{path}: {a!r} -> {b!r}"


for stage in ("flag", "calibrate", "apply", "image", "selfcal"):
    if not (M / "run" / stage / "summary.json").exists():
        continue
    a, b = view(M, stage), view(B, stage)
    raw = list(diff(a, b))
    rest = list(diff(drop(a, "gemclean_sha256"), drop(b, "gemclean_sha256")))
    print(
        f"{stage}: {len(raw)} differences after the path swap; {len(rest)} without gemclean_sha256"
    )
    for line in rest:
        print("  ", line)
