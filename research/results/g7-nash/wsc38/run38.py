# SPDX-License-Identifier: MIT
"""g7-nash section 10.1: snelkat, WSClean 3.8 and 3.7 on G7's case. Inside the exclusive hold.

    python3 -I run38.py j16 VER ARM REP [FLAG ...]   # WSClean VER (37, 38) at -j 16; FLAGs as tune.py
    python3 -I run38.py gem16 ARM REP                # GeMClean (snelkat 0.7.0) GD or GC at -j 16
    python3 -I run38.py search LABEL ARM [FLAG ...]  # one search run of 3.8 (or GD/GC), -j 16
    python3 -I run38.py j1 VER ARM REP               # WSClean VER at -j 1, section 8's command
    python3 -I run38.py gem1 ARM REP                 # GeMClean at -j 1

Section 9's tune.py and g7_nash.py run, unchanged (copy, sync, pre-read, measure.py, node 1,
validity), with the run root moved to this amendment's and the SIF chosen by VER. Runs land in
R/<v37|v38|gem|search-LABEL|j1-v37|j1-v38|j1-gem>/runs/<ARM>-j<J>-r<REP>/. Rep 1 at -j 16 keeps
its FITS (g7_nash.py's rule) for the image checks.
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
    k = a[0]
    if k == "j16":
        ver, arm, rep, flags = a[1], a[2], a[3], a[4:]
        assert arm in g.WSC, arm
        g.SIF = SIF[ver]
        return tune.main(f"v{ver}", arm, rep, flags)
    if k == "gem16":
        assert a[1] in g.GEM, a[1]
        return tune.main("gem", a[1], a[2], [])
    if k == "search":
        label, arm, flags = a[1], a[2], a[3:]
        g.SIF = SIF["38"]
        return tune.main(f"search-{label}", arm, "1", flags)
    if k in ("j1", "gem1"):
        if k == "j1":
            ver, arm, rep = a[1:4]
            assert arm in g.WSC, arm
            g.SIF = SIF[ver]
            g.R = R / f"j1-v{ver}"
        else:
            arm, rep = a[1:3]
            assert arm in g.GEM, arm
            g.R = R / "j1-gem"
        return g.run(arm, 1, rep)
    sys.exit(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
