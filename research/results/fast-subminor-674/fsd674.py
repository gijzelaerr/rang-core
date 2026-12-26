# SPDX-License-Identifier: MIT
"""fast-subminor-674 (research/fast-subminor-674.md): fast-subminor-depth's fsd.py, unchanged,
with its run root, venv and commit replaced. Same commands: prep, run NAME, done NAME, post NAME,
differing, pairs, score."""

import os
import sys
from pathlib import Path

O = Path("/home/gijs/rang-data/outputs")
T = O / "20261226-fsd674"
os.environ["FSD_T"] = str(T)  # read by fsd.py at import: T and PRISTINE
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "fast-subminor-depth"))
import fsd

fsd.V = T / "venv-M674"
fsd.MAIN = "c5f9e261"

if __name__ == "__main__":
    what, args = sys.argv[1], sys.argv[2:]
    if what == "prep":
        fsd.prep()
    elif what == "run":
        fsd.run(args[0])
    elif what == "done":
        sys.exit(0 if fsd.done(args[0]) else 1)
    elif what == "post":
        fsd.post(args[0])
    elif what == "differing":
        print(" ".join(fsd.differing()))
    elif what == "pairs":
        fsd.pairs("smoke" in args)
    elif what == "score":
        fsd.score("smoke" in args)
    else:
        sys.exit(__doc__)
