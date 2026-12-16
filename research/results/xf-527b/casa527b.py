# SPDX-License-Identifier: MIT
"""Issue #527: CASA 6.7.6.14 polcal Xf on the reporter's visibilities, with
the reporter's K, G, B, Gpol, Kcross tables (research/xf-527b.md).

    python -I casa527b.py ROOT BLOCK [BLOCK ...]

Per block: a fresh copy ROOT/work/<b>/casa.ms of ROOT/in/<b>/ms, setjy
(manual: the `nrao` model, rang.calmodels.NRAO_XCAL, as CARACal sets it),
polcal poltype Xf (solint inf, combine scan, uvrange >150, CASA defaults
otherwise, preavg 300 s), the table read back into ROOT/work/<b>/casa_xf.npz
with MODEL_DATA's first row. FEED already holds -90 deg (checked). rang's
`linearvalid` interp is given to CASA as `linear` (CASA has no such mode).
The copy is deleted at the end."""

import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np
from casatasks import polcal, setjy
from casatools import table

NRAO = {
    "3C286": dict(flux=14.7172, spix=[-0.4507, -0.1798, 0.0357], p=0.098, chi=0.575959),
    "3C138": dict(
        flux=8.33843, spix=[-0.4981, -0.1552, -0.0102, 0.0223], p=0.078, chi=-0.16755
    ),
}
BLOCKS = {
    "1674958555": ("3C286", "linear"),
    "1697172839": ("3C138", "linear"),
    "1698562253": ("3C286", "linear"),
    "1700804152": ("3C286", "linear"),
}


def read_col(path, col):
    tb = table()
    tb.open(str(path))
    try:
        return tb.getcol(col)
    finally:
        tb.close()


def run(root, b):
    src, interp = BLOCKS[b]
    m = NRAO[src]
    work = root / "work" / b
    work.mkdir(parents=True, exist_ok=True)
    vis = work / "casa.ms"
    if vis.exists():
        shutil.rmtree(vis)
    shutil.copytree(root / "in" / b / "ms", vis)
    t0 = time.perf_counter()
    setjy(
        vis=str(vis), field="0", standard="manual", fluxdensity=[m["flux"], 0, 0, 0],
        spix=m["spix"], reffreq="1.47GHz", polindex=[m["p"]], polangle=[m["chi"]],
        rotmeas=0.0, scalebychan=True, usescratch=True,
    )  # fmt: skip
    tabs = root / "in" / b / "tables"
    cal = work / "casa_Xf"
    if cal.exists():
        shutil.rmtree(cal)
    polcal(
        vis=str(vis), caltable=str(cal), field="0", uvrange=">150", solint="inf",
        combine="scan", poltype="Xf", refant="",
        gaintable=[str(tabs / n) for n in ("K", "G", "B", "Gpol", "Kcross")],
        interp=[interp] * 4 + ["nearest"],
    )  # fmt: skip
    wall = time.perf_counter() - t0
    cp = read_col(cal, "CPARAM")  # (1, nchan, nrow)
    fl = read_col(cal, "FLAG")
    err = read_col(cal, "PARAMERR")
    snr = read_col(cal, "SNR")
    model0 = read_col(vis, "MODEL_DATA")[:, :, 0]  # (corr, chan) of row 0
    np.savez_compressed(
        work / "casa_xf.npz", x=cp[0, :, 0], flag=fl[0, :, 0], err=err[0, :, 0],
        snr=snr[0, :, 0], model_row0=model0,
    )  # fmt: skip
    shutil.rmtree(vis)
    return {"block": b, "wall_s": round(wall, 1), "rows": int(cp.shape[2]),
            "flagged_fraction": float(fl[0, :, 0].mean())}  # fmt: skip


def main(argv):
    root = Path(argv[0])
    out = []
    for b in argv[1:]:
        out.append(run(root, b))
        print(json.dumps(out[-1]), flush=True)
    (root / "work" / "casa527b.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
