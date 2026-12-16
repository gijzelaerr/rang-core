# SPDX-License-Identifier: MIT
"""#551 post hoc (not part of the rule): where each arm's negative model sits.
Usage: where551.py RUNROOT SEED..."""

import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits


def main(root, seeds):
    root = Path(root)
    for seed in seeds:
        t = json.loads((root / f"s{seed}.truth.json").read_text(encoding="utf-8"))
        n = t["size"]
        c = n // 2
        g = t["gaussian"]
        yy, xx = np.mgrid[0:n, 0:n]
        ext = np.hypot(xx - (c + g["dx"]), yy - (c + g["dy"])) <= 2 * g["fwhm_px"]
        near = np.zeros((n, n), bool)
        for dx, dy, _ in t["points"]:
            near |= np.hypot(xx - (c + dx), yy - (c + dy)) <= 6
        for arm in "ABC":
            final = (
                root / f"out/s{seed}-{arm}/x.ms.rang-run/selfcal/GEMCLEAN_BENCH/final"
            )
            m = fits.getdata(final / "image-model.fits").squeeze().astype(float)
            neg = np.where(m < 0, m, 0.0)
            parts = [neg[ext].sum(), neg[~ext & near].sum(), neg[~ext & ~near].sum()]
            line = (
                f"{seed} {arm} negative Jy: extended {parts[0]:.4f}, within 6 px of "
                f"a point {parts[1]:.4f}, elsewhere {parts[2]:.4f}"
            )
            mask = final / "breizorro-mask.fits"
            if mask.is_file():
                mk = fits.getdata(mask).squeeze() != 0
                line += (
                    f"; inside the breizorro mask {neg[mk].sum():.4f} ({mk.sum()} px)"
                )
            print(line)


if __name__ == "__main__":
    main(sys.argv[1], [int(s) for s in sys.argv[2:]])
