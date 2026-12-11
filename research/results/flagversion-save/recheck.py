# SPDX-License-Identifier: MIT
"""Recheck a dev_bench pair whose `differences` are not empty (#467, from
#457's).

    python recheck.py <runs>/<base arm> <runs>/<branch arm>

Explains each difference listed in the branch arm's bench.json, or
prints it as unexplained:
- `<stage> flagversions/rang-writeback.json`: the write-back journal
  (pid, host, start and end times, the time-named version), volatile
  (main's dev_bench.py hashes it without those since #457).
- `image/summary.json`, `selfcal/summary.json` (run directory): compared
  again with `_stable`, the interpreter's worktree written as the branch's,
  and without `gemclean_sha256` (the extension's hash) and the embedded
  hash of `image-report.json` (whose own file the bench hashes equal).
Exit 0 when nothing is unexplained.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.home() / "Worktrees/rang/flagversion-save/tools"))
import dev_bench

BASE_TREE = "/Worktrees/rang/flagversion-save-base/"
BRANCH_TREE = "/Worktrees/rang/flagversion-save/"


def _clean(value):
    if isinstance(value, dict):
        return {
            k: _clean(v)
            for k, v in value.items()
            if k != "gemclean_sha256" and k != "image-report.json"
        }
    if isinstance(value, list):
        return [_clean(v) for v in value]
    if isinstance(value, str):
        return value.replace(BASE_TREE, BRANCH_TREE)
    return value


def summary(arm, rel):
    data = json.loads((arm / "run" / rel).read_text())
    return _clean(dev_bench._stable(data, str(arm)))


def main(base, branch):
    base, branch = Path(base), Path(branch)
    diffs = json.loads((branch / "bench.json").read_text())["differences"]
    left = []
    for d in diffs:
        where = d.split(":")[0]
        if where.endswith(" flagversions/rang-writeback.json"):
            print(f"journal (volatile): {d}")
        elif where in ("image/summary.json", "selfcal/summary.json"):
            same = summary(base, where) == summary(branch, where)
            print(f"{where}: {'equal' if same else 'DIFFERS'} after the path swap")
            if not same:
                left.append(d)
        else:
            left.append(d)
    print(f"unexplained: {left}")
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
