# SPDX-License-Identifier: MIT
"""g7-nash section 10 (amendment 2): WSClean 3.8 against 3.7 on G7's case. Inside the exclusive hold.

    python3 -I run38.py ref                  # GD once (untimed for the rule): beam, sigma, block check
    python3 -I run38.py j16 VER ARM PAIR     # step 1: ARM (WN or WM) with T4, WSClean VER (37 or 38)
    python3 -I run38.py j1 VER               # step 2: WM at -j 1, default settings (no T4)

Section 9's tune.py and g7_nash.py run, unchanged (copy, sync, pre-read, measure.py, node 1,
validity), with the run root moved to this amendment's and the SIF chosen by VER. Runs land in
R/v<VER>/runs/<ARM>-j16-r<PAIR>/ (pair 1 keeps its FITS for the image check, g7_nash.py's rule),
R/ref/runs/GD-j16-r1/ and R/j1-v<VER>/runs/WM-j1-r1/.
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "wsc-tune"), str(HERE.parent)]
import g7_nash as g
import tune

W = Path("/home/gijs/rang-data/outputs/20261223-wsc38")
R = W / "g7"
SIF = {
    "37": g.SIF,
    "38": "/home/gijs/rang-data/oracles/wsclean-native-nash-3.8/rang-wsclean-native-nash_3.8.sif",
}
g.MS = R / "inputs/cal.ms"
g.V = R / "venv-070"
tune.R = R


def main(a):
    if a[0] == "ref":
        return tune.main("ref", "GD", "1", [])
    if a[0] == "j16":
        ver, arm, pair = a[1:4]
        assert arm in ("WN", "WM"), arm
        g.SIF = SIF[ver]
        return tune.main(f"v{ver}", arm, pair, ["@shm"])
    if a[0] == "j1":
        g.SIF = SIF[a[1]]
        g.R = R / f"j1-v{a[1]}"
        return g.run("WM", 1, 1)
    sys.exit(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
