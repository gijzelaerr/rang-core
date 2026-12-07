# SPDX-License-Identifier: MIT
"""arms.py BIN ARM: one arm of research/coarse-scales.md, stage 0, on the simulated sky H4.

    arms.py BIN ARM [--base]

ARM is <set>-<lattice>: set P (plain, the f32 default), D (-multiscale-double) or A (f32 with
-auto-mask 6 -auto-threshold 1, no -abs-threshold); lattice c (control, no flag), 13 or 6.
--base runs the binary of origin/main under the name <ARM>-base (the byte-identity reference).
Runs natively on Windows into $CS_OUT/runs/<ARM>/g-*; a row per run in $CS_OUT/runs.tsv. Run it
under tools/heavy_lock.py (shared, 8 slots). Settings: G5's H4 run (research/g5-multiscale.md,
section 3) at -j 8. Adapted from research/results/gemclean-ms-mask-scripts/runs.py.
"""

import os
import subprocess
import sys
import time
from pathlib import Path

O = Path(os.environ.get("CS_OUT", "D:/rang/tmp/20261207-coarse-scales"))
H4 = os.environ.get("CS_MS", str(O / "data" / "h4.ms"))

BASE = [
    "-size",
    "2048",
    "2048",
    "-scale",
    "1.5asec",
    "-weight",
    "briggs",
    "0.5",
    "-niter",
    "1000000",
    "-gain",
    "0.1",
    "-mgain",
    "0.8",
    "-nmiter",
    "1000",
    "-data-column",
    "DATA",
    "-field",
    "0",
    "-j",
    "8",
    "-multiscale",
]
SETS = {
    "P": ["-abs-threshold", "0.0001"],
    "D": ["-abs-threshold", "0.0001", "-multiscale-double"],
    "A": ["-auto-mask", "6", "-auto-threshold", "1"],
}


def arm_args(arm):
    kind, lattice = arm.split("-")
    extra = [] if lattice == "c" else ["-multiscale-lattice", lattice]
    return BASE + SETS[kind] + extra


def main():
    binary, arm = sys.argv[1:3]
    name = arm + ("-base" if "--base" in sys.argv else "")
    d = O / "runs" / name
    d.mkdir(parents=True, exist_ok=True)
    cmd = [binary, "-name", str(d / "g"), *arm_args(arm), H4]
    t = time.time()
    with open(d / "log.txt", "w") as log:
        rc = subprocess.call(cmd, stdout=log, stderr=subprocess.STDOUT)
    wall = time.time() - t
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
    with open(O / "runs.tsv", "a") as f:
        f.write(f"{name}\t{rc}\t{wall:.1f}\t{stamp}\t{Path(binary).name}\n")
    print(f"{name} rc={rc} wall={wall:.1f}s")
    sys.exit(rc)


if __name__ == "__main__":
    main()
