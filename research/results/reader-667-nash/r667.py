# SPDX-License-Identifier: MIT
"""reader-667-nash (research/reader-667-nash.md): speed-main-vs-070's speed.py, unchanged, with its run
root and pinned main replaced. V is main fc0e33ea, M is main + PR 667 (ed2e6777). Commands: prep,
build, run NAME, done NAME, compare [smoke]."""

import os
import sys
from pathlib import Path

O = Path("/home/gijs/rang-data/outputs")
T = O / "20261226-r667"
os.environ["SPEED_T"] = str(T)  # read by speed.py at import
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "speed-main-vs-070"))
import speed

speed.MAIN_PIN = "fc0e33ea"
V, M = "fc0e33ea", "ed2e6777"
speed.V070 = V  # prep() builds arm V from this commit

if __name__ == "__main__":
    what, args = sys.argv[1], sys.argv[2:]
    if what == "prep":
        speed.prep()
    elif what == "build":
        speed.build("V", V)
        speed.build("M", M)
    elif what == "run":
        speed.run(args[0])
    elif what == "done":
        sys.exit(0 if speed.done(args[0]) else 1)
    elif what == "compare":
        speed.compare("smoke" in args)
    else:
        sys.exit(__doc__)
