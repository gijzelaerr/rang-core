# SPDX-License-Identifier: MIT
"""Issue #446: CASA's side of the flagged-solution interpolation oracle;
imports no `rang`. In `rang-o-casa:6.7.6.14`:

    /opt/casa/bin/python -I casa_side.py build /run   # /run/base.ms
    /opt/casa/bin/python -I casa_side.py apply /run   # /run/casa-<arm>.npz

`build` simulates a 6-antenna, 4-channel, 4-correlation MS: a calibrator
(field 0) in four 2-dump scans between target (field 1) scans, the target
also before the first and after the last calibrator scan. DATA is seeded
random. The tables T.G and T.B (four intervals, one per calibrator scan,
with flagged solutions) are written by rang's side, `oracle.py tables`. `apply` runs applycal per arm on a copy of base.ms
(gainfield '', calwt False, applymode 'calflag') and exports CORRECTED_DATA,
FLAG, FLAG_ROW, FIELD_ID, ANTENNA1, ANTENNA2, TIME as (row, chan, corr).
"""

import json
import shutil
import sys
from pathlib import Path

import numpy as np

SEED = 446
NANT, NCHAN = 6, 4

ARMS = {
    "G-linear": (["T.G"], ["linear"]),
    "G-nearest": (["T.G"], ["nearest"]),
    "B-linear": (["T.B"], ["linear"]),
    "B-nearest": (["T.B"], ["nearest,linear"]),
    "GB-linear": (["T.G", "T.B"], ["linear", "linear"]),
}


def build(run):
    from casatools import measures, simulator, table

    run = Path(run)
    ms = run / "base.ms"
    if ms.exists():
        shutil.rmtree(ms)
    me, sm = measures(), simulator()
    sm.open(str(ms))
    rng = np.random.default_rng(SEED)
    x = rng.uniform(-400, 400, NANT)
    y = rng.uniform(-400, 400, NANT)
    sm.setconfig(
        telescopename="MeerKAT",
        x=list(x),
        y=list(y),
        z=[0.0] * NANT,
        dishdiameter=[13.5] * NANT,
        mount=["alt-az"] * NANT,
        antname=[f"m{i:03d}" for i in range(NANT)],
        padname=[f"p{i}" for i in range(NANT)],
        coordsystem="local",
        referencelocation=me.position("WGS84", "21.443deg", "-30.713deg", "1038m"),
    )
    sm.setspwindow(
        spwname="L",
        freq="1.30GHz",
        deltafreq="10MHz",
        freqresolution="10MHz",
        nchannels=NCHAN,
        stokes="XX XY YX YY",
    )
    sm.setfeed(mode="perfect X Y")
    sm.setfield(sourcename="CAL", sourcedirection=me.direction("J2000", "04h08m20s", "-65d45m09s"))
    sm.setfield(sourcename="TGT", sourcedirection=me.direction("J2000", "05h00m00s", "-60d00m00s"))
    sm.setlimits(shadowlimit=0.0, elevationlimit="0deg")
    sm.setauto(autocorrwt=0.0)
    sm.settimes(
        integrationtime="8s",
        usehourangle=False,
        referencetime=me.epoch("utc", "2024/06/01/22:00:00"),
    )
    t = 0
    for i, (field, ndump) in enumerate(
        [("TGT", 3), ("CAL", 2), ("TGT", 3), ("CAL", 2), ("TGT", 3), ("CAL", 2),
         ("TGT", 3), ("CAL", 2), ("TGT", 3)]
    ):
        sm.observe(field, "L", starttime=f"{t}s", stoptime=f"{t + 8 * ndump}s")
        t += 8 * ndump + 8
    sm.close()

    tb = table()
    tb.open(str(ms), nomodify=False)
    shape = tb.getcol("DATA").shape
    data = (rng.normal(1, 0.3, shape) + 1j * rng.normal(0, 0.3, shape)).astype(np.complex64)
    tb.putcol("DATA", data)
    tb.putcol("FLAG", np.zeros(shape, bool))
    tb.putcol("FLAG_ROW", np.zeros(shape[-1], bool))
    tb.close()
    print(json.dumps({"rows": int(shape[-1]), "shape": list(shape)}))


def export(ms, out):
    from casatools import table

    tb = table()
    tb.open(str(ms))
    arr = {c: np.ascontiguousarray(np.transpose(tb.getcol(c), (2, 1, 0)))
           for c in ("CORRECTED_DATA", "FLAG")}
    for c in ("FLAG_ROW", "FIELD_ID", "ANTENNA1", "ANTENNA2", "TIME"):
        arr[c] = tb.getcol(c)
    tb.close()
    np.savez_compressed(out, **arr)


def apply(run):
    from casatasks import applycal

    run = Path(run)
    for arm, (tabs, interp) in ARMS.items():
        ms = Path("/tmp") / f"casa-{arm}.ms"
        if ms.exists():
            shutil.rmtree(ms)
        shutil.copytree(run / "base.ms", ms)
        applycal(
            vis=str(ms),
            gaintable=[str(run / t) for t in tabs],
            gainfield=[""] * len(tabs),
            interp=interp,
            calwt=[False] * len(tabs),
            applymode="calflag",
            flagbackup=False,
        )
        export(ms, run / f"casa-{arm}.npz")
        shutil.rmtree(ms)
        print(arm, "done")


if __name__ == "__main__":
    {"build": build, "apply": apply}[sys.argv[1]](sys.argv[2])
