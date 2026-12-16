# SPDX-License-Identifier: MIT
"""#541 dual gap (research/dual-gap-541.md): GeMClean dual-mode models against
WSClean 3.7 dual on the #541 runs P and J. Run in the #541 run root.
Usage: compare.py TAG... (output directories out/{P,J}-gem-dual{TAG})"""

import sys
from pathlib import Path

import numpy as np
from astropy.io import fits

MODEL = {"P": "img-model.fits", "J": "img-MFS-model.fits"}


def plane(path):
    return fits.getdata(path).squeeze().astype(np.float64)


def main(tags):
    for run, name in MODEL.items():
        w = plane(Path(f"out/{run}-wsc-dual") / name)
        for tag in tags:
            d = Path(f"out/{run}-gem-dual{tag}")
            if not (d / name).is_file():
                continue
            g = plane(d / name)
            cycles = (d / "log.txt").read_text(encoding="utf-8").count("gemclean cycle")
            print(
                f"{run}{tag}: support G {(g != 0).sum()} W {(w != 0).sum()}, "
                f"G only {((g != 0) & (w == 0)).sum()}, W only {((w != 0) & (g == 0)).sum()}, "
                f"model flux G {g.sum():.5f} W {w.sum():.5f}, GeMClean cycles {cycles}"
            )


if __name__ == "__main__":
    main(sys.argv[1:])
