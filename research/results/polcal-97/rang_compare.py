# SPDX-License-Identifier: MIT
"""rang's side of issue #97's oracle (research/polcal-strategies-97.md):
Xfparang+QU, Df poltype Dflls with and without a refant, and the DfLLS
apply, against CASA 6.7.6's outputs written by `casa_polcal.py` in WORK.

    python rang_compare.py WORK [SRC]  ->  WORK/rang_compare.json

With SRC (the sim's directory), Q and U are also compared with the truth.
"""

import json
import sys
import warnings
from pathlib import Path

import numpy as np
from rang import cal_apply, cal_pol
from rang.formats import caltable

warnings.simplefilter("ignore")
work = Path(sys.argv[1])
ms = work / "work.ms"
pre = [caltable.read(work / f"truth.{k}") for k in ("K", "B", "G", "Kcross")]
xf_truth = caltable.read(work / "truth.Xf")
casa = np.load(work / "casa_out.npz")
out = {}

# Xfparang+QU: CASA's X per channel and Q, U.
t, sol, ld = cal_pol.xfparang_qu(
    ms, field_id=1, combine="scan", gaintable=pre, interp=["nearest"] * 4,
    weight_column=None, solve_calwt=True,
)  # fmt: skip
cx = casa["XfQU_CPARAM"][0, :, 0]
dx = np.degrees(np.abs(np.angle(sol.x[0] / cx)))
qu = casa["XfQU_QU"].reshape(-1)
out["xfparang"] = {
    "x_median_deg": float(np.median(dx)),
    "x_p95_deg": float(np.percentile(dx, 95)),
    "x_max_deg": float(dx.max()),
    "flags_equal": bool(np.array_equal(~sol.ok[0], casa["XfQU_FLAG"][0, :, 0])),
    "q": sol.settings["q"], "u": sol.settings["u"],
    "q_casa": float(qu[0]), "u_casa": float(qu[1]),
    "dq": abs(sol.settings["q"] - float(qu[0])),
    "du": abs(sol.settings["u"] - float(qu[1])),
}  # fmt: skip
if len(sys.argv) > 2:
    stokes = np.load(Path(sys.argv[2]) / "truth.npz")["calibrator_stokes"][1]
    q_t = float(np.mean(stokes[:, 1] / stokes[:, 0]))
    u_t = float(np.mean(stokes[:, 2] / stokes[:, 0]))
    out["xfparang"].update({
        "q_truth": q_t, "u_truth": u_t,
        "rang_qu_err": float(np.hypot(sol.settings["q"] - q_t, sol.settings["u"] - u_t)),
        "casa_qu_err": float(np.hypot(float(qu[0]) - q_t, float(qu[1]) - u_t)),
    })  # fmt: skip
caltable.write(t, work / "rang.Xfparang")

# Dflls with the refant and with none (CARACal's refant='').
for name, refant in (("Dflls", 0), ("Dflls_noref", None)):
    t, sol, _ = cal_pol.df(
        ms, field_id=1, combine="scan", refant=refant, minsnr=0.0, minblperant=1,
        gaintable=pre + [xf_truth], interp=["nearest"] * 5, weight_column=None,
        solve_calwt=True, poltype="Dflls",
    )  # fmt: skip
    d = np.transpose(sol.d[0], (2, 0, 1))  # (2, chan, ant) as CASA's CPARAM
    c = casa[f"{name}_CPARAM"]
    diff = np.abs(d - c)
    out[name] = {
        "median": float(np.median(diff)),
        "p95": float(np.percentile(diff, 95)),
        "max": float(diff.max()),
        "flags_equal": bool(np.array_equal(np.transpose(sol.flags[0], (2, 0, 1)),
                                           casa[f"{name}_FLAG"])),
        "antenna2": sorted({int(a) for a in t.column("ANTENNA2")}),
    }  # fmt: skip
    caltable.write(t, work / f"rang.{name}")

# The DfLLS apply: CASA's own Dflls table (some solutions flagged), applied by
# rang and by CASA applycal (`casa_polcal.py`), on field 1.
z = np.load(work / "casa_apply.npz")
tab = caltable.read(work / "casa.Dflls_flagged")
with __import__("rang").core_ms.open_table(ms / "SPECTRAL_WINDOW") as sw:
    freq = np.asarray(sw.getcol("CHAN_FREQ")[0], float)
cd, fl = cal_apply.apply(
    z["d"], z["fl_in"], z["t"], z["a1"], z["a2"], freq, [tab], field_id=1,
    interp="nearest",
)  # fmt: skip
live = ~z["fl_out"]
scale = np.abs(z["cd"]).max(axis=-1, keepdims=True)
rel = np.abs(cd - z["cd"]) / np.where(scale > 0, scale, 1)
out["apply"] = {
    "flags_equal": bool(np.array_equal(fl, z["fl_out"])),
    "median": float(np.median(rel[live])),
    "p95": float(np.percentile(rel[live], 95)),
    "max": float(rel[live].max()),
}
(work / "rang_compare.json").write_text(
    json.dumps(out, indent=1), encoding="utf-8", newline="\n"
)
print(json.dumps(out, indent=1))
