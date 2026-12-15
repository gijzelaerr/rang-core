# SPDX-License-Identifier: MIT
"""CASA 6.7.6's side of issue #97's polfromgain row
(research/polcal-strategies-97.md section 3b): on WORK (casa_polcal.py's
work dir: work.ms and the truth tables), gaincal G per integration on the
polarised calibrator (field 1) against an unpolarised model
(smodel=[1, 0, 0, 0], parang=False, K and B pre-applied, CARACal's
gain_xcal_1), then polfromgain with a corrected copy.

    python casa_polfromgain.py WORK SOLINT   (CASA 6.7.6.14, tools/oracles/casa)
"""

import json
import shutil
import sys
from pathlib import Path

import casatasks
import casatools

work, solint = Path(sys.argv[1]), sys.argv[2]
t = json.loads((work / "tables.json").read_text())["tables"]
vis = str(work / "work.ms")
md = casatools.msmetadata()
md.open(vis)
xcal = md.fieldnames()[1]
md.close()
meta = json.loads((work.parent / "clean" / "truth.json").read_text())
refant = meta["antenna_names"][meta["gauge"]["refant"]]
gpol = work / f"pfg.G.{solint}"
out = work / f"pfg.Gcorr.{solint}"
for p in (gpol, out):
    shutil.rmtree(p, ignore_errors=True)
pre = [str(work.parent / t[k]) for k in ("K", "B")]
casatasks.gaincal(vis=vis, caltable=str(gpol), field=xcal, refant=refant,
                  solint=solint, combine="", parang=False, gaintype="G",
                  calmode="ap", refantmode="strict", smodel=[1, 0, 0, 0],
                  minsnr=0.0, gaintable=pre, interp=["nearest"] * 2)  # fmt: skip
res = casatasks.polfromgain(vis=vis, tablein=str(gpol), caltable=str(out))
(work / f"pfg_casa.{solint}.json").write_text(json.dumps(res, indent=1))
print(json.dumps(res))
