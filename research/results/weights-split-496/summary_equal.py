# SPDX-License-Identifier: MIT
"""Compare two runs' summary.json under #440's normalisation: dev_bench._stable
applied, the binary (`gemclean`, `gemclean_sha256`) dropped, the arm's venv
and run directory read as main-1's. Usage: summary_equal.py <src-tools> <a> <b>
(run directories); prints each stage's verdict, exits 1 on a difference. A
stage neither run has (dev-img-3k has no selfcal) is skipped."""

import json
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
import dev_bench


def norm(run, stage):
    text = (Path(run) / "run" / stage / "summary.json").read_text()
    arm = Path(run).name.split("-")[0]
    text = text.replace(f"venv-{arm}", "venv-main").replace(str(Path(run)), "<out>")

    def drop(v):
        if isinstance(v, dict):
            return {
                k: drop(x)
                for k, x in v.items()
                if k not in ("gemclean", "gemclean_sha256")
            }
        if isinstance(v, list):
            return [drop(x) for x in v]
        return v

    return drop(dev_bench._stable(json.loads(text)))


bad = 0
for stage in ("image", "selfcal"):
    have = [(Path(r) / "run" / stage / "summary.json").exists() for r in sys.argv[2:4]]
    if not any(have):
        print(stage, "absent in both")
        continue
    same = norm(sys.argv[2], stage) == norm(sys.argv[3], stage)
    bad += not same
    print(stage, "equal" if same else "DIFFERENT")
sys.exit(1 if bad else 0)
