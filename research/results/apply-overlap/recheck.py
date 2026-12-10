"""For each branch arm, the bench.json differences recomputed with the main
arm's worktree path (apply-overlap-main) written as the branch one: the two
arms ran from two worktrees, so interpreter paths in the stage summaries
differ (issue #450). Prints what still differs."""

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.home() / "Worktrees/rang/apply-overlap/tools"))
import dev_bench as db  # noqa: E402

R = Path.home() / "rang-data/outputs/20261210-apply-overlap"


def h(path, out):
    text = path.read_text().replace("apply-overlap-main/", "apply-overlap/")
    data = json.loads(text)
    stable = json.dumps(db._stable(data, out), sort_keys=True)
    return hashlib.sha256(stable.encode()).hexdigest()


for arg in sys.argv[1:]:
    b, m = arg.split(":")
    diffs = json.loads((R / b / "bench.json").read_text())["differences"]
    left = []
    for d in diffs:
        stage, rel = d.split(":")[0].split("/", 1)
        pb, pm = R / b / "run" / stage / rel, R / m / "run" / stage / rel
        if not (pb.suffix == ".json" and pb.exists() and pm.exists()):
            left.append(d)
        elif h(pb, str(R / b)) != h(pm, str(R / m)):
            left.append(d)
    print(f"{b} vs {m}: bench differences {len(diffs)}, after the path swap {left}")
