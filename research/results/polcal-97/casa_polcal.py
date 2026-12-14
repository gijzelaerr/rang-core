# SPDX-License-Identifier: MIT
"""CASA 6.7.6's side of issue #97's oracle (research/polcal-strategies-97.md),
on a `rang.simtruth_ms` poldx MS in SRC (with truth.npz, truth.json): the
truth tables (examples/a1_simtruth_casa.py), then on field 1 (the polarised
calibrator) `polcal` Xfparang+QU, Dflls with the truth's refant and with
refant='', and Df; then `applycal` of the Dflls table with some solutions
and some data flagged.

    python casa_polcal.py SRC WORK   (CASA 6.7.6.14, tools/oracles/casa)
"""

import json
import shutil
import sys
from pathlib import Path

import casatasks
import casatools
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "examples"))
import a1_simtruth_casa as A

src, work = Path(sys.argv[1]), Path(sys.argv[2])
work.mkdir(parents=True, exist_ok=True)
A.make_tables(str(next(src.glob("*.ms"))), str(src / "truth.npz"),
              str(src / "truth.json"), str(work))  # fmt: skip
t = json.loads((work / "tables.json").read_text())["tables"]
vis = str(work / "work.ms")
xcal = A._fields(vis)[1]
meta = json.loads((src / "truth.json").read_text())
refant = meta["antenna_names"][meta["gauge"]["refant"]]
pre = [t[k] for k in ("K", "B", "G", "Kcross")]
common = {"vis": vis, "field": xcal, "solint": "inf", "combine": "scan,obs",
          "minsnr": 0.0, "minblperant": 1}  # fmt: skip
runs = {
    "XfQU": {"poltype": "Xfparang+QU", "refant": refant, "gaintable": pre},
    "Dflls": {"poltype": "Dflls", "refant": refant, "gaintable": pre + [t["Xf"]]},
    "Dflls_noref": {"poltype": "Dflls", "refant": "", "gaintable": pre + [t["Xf"]]},
    "Df": {"poltype": "Df", "refant": refant, "gaintable": pre + [t["Xf"]]},
}
tb = casatools.table()
out = {}
for name, opts in runs.items():
    path = work / f"casa.{name}"
    shutil.rmtree(path, ignore_errors=True)
    casatasks.polcal(caltable=str(path), interp=["nearest"] * len(opts["gaintable"]),
                     **common, **opts)  # fmt: skip
    tb.open(str(path))
    for c in ("CPARAM", "FLAG", "ANTENNA2"):
        out[f"{name}_{c}"] = tb.getcol(c)
    if "QU" in tb.keywordnames():
        out[f"{name}_QU"] = np.asarray(tb.getkeyword("QU")["QU"], float)
    out[f"{name}_VisCal"] = np.array(str(tb.getkeyword("VisCal")))
    tb.close()
np.savez(work / "casa_out.npz", **out)

# applycal of the Dflls table with solutions flagged (d_x of antenna 3 in
# channels 0-9, d_y of antenna 5 in 20-29) and XX of antenna 7 flagged in
# channels 40-49 of the data.
tab = work / "casa.Dflls_flagged"
shutil.rmtree(tab, ignore_errors=True)
shutil.copytree(work / "casa.Dflls", tab)
tb.open(str(tab), nomodify=False)
f, a = tb.getcol("FLAG"), tb.getcol("ANTENNA1")
f[0, 0:10, np.flatnonzero(a == 3)[0]] = True
f[1, 20:30, np.flatnonzero(a == 5)[0]] = True
tb.putcol("FLAG", f)
tb.close()
tb.open(vis, nomodify=False)
flag0 = tb.getcol("FLAG")
a1, a2 = tb.getcol("ANTENNA1"), tb.getcol("ANTENNA2")
flag = flag0.copy()
flag[0, 40:50, (a1 == 7) | (a2 == 7)] = True
tb.putcol("FLAG", flag)
tb.close()
casatasks.applycal(vis=vis, gaintable=[str(tab)], interp=["nearest"], calwt=[False],
                   parang=False, applymode="calflag", flagbackup=False)  # fmt: skip
tb.open(vis, nomodify=False)
q = tb.query("FIELD_ID==1")
np.savez(
    work / "casa_apply.npz",
    d=np.transpose(q.getcol("DATA"), (2, 1, 0)),
    cd=np.transpose(q.getcol("CORRECTED_DATA"), (2, 1, 0)),
    fl_out=np.transpose(q.getcol("FLAG"), (2, 1, 0)),
    t=q.getcol("TIME"), a1=q.getcol("ANTENNA1"), a2=q.getcol("ANTENNA2"),
)  # fmt: skip
rows = q.rownumbers()
q.close()
fl_in = np.transpose(flag[:, :, rows], (2, 1, 0))
tb.putcol("FLAG", flag0)
tb.close()
z = dict(np.load(work / "casa_apply.npz"))
np.savez(work / "casa_apply.npz", fl_in=fl_in, **z)
print("done", {k: str(v) for k, v in out.items() if k.endswith("VisCal")})
