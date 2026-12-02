"""Does dXf track the between-arm X-Y phase of the chain Xf was solved through (K G B Gpol Kcross on the xcal)?"""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, "/home/gijs/Worktrees/rang/uhf-gate/python")
from rang import cal_apply, core_ms
from rang.formats import caltable

R = "/home/gijs/rang-data/outputs/uhf-gate-20261126/D/R"
MS = "/home/gijs/rang-data/outputs/uhf-gate-20261126/D/1752418159.ms"
with core_ms.open_table(MS) as t:
    c = {n: t.getcol(n) for n in ("TIME", "ANTENNA1", "ANTENNA2", "FIELD_ID")}
with core_ms.open_table(MS + "/SPECTRAL_WINDOW") as t:
    freq = t.getcol("CHAN_FREQ")[0]
with core_ms.open_table(MS + "/FIELD") as t:
    names = [str(n) for n in t.getcol("NAME")]
xcal = names.index("J1331+3030")
terms = ("K", "G", "B", "Gpol", "Kcross")
rt = [caltable.read(f"{R}/rang-run/calibrate/{n}") for n in terms]
ct = [caltable.read(f"{R}/casa/tables/{n}") for n in terms]
rows = (c["FIELD_ID"] == xcal) & (c["ANTENNA1"] != c["ANTENNA2"])
times = np.unique(c["TIME"][rows])
t0 = times[len(times) // 2]
m = rows & (c["TIME"] == t0)
n = int(m.sum())
ones = np.ones((n, len(freq), 4), np.complex64)
args = (
    np.zeros(ones.shape, bool),
    c["TIME"][m],
    c["ANTENNA1"][m],
    c["ANTENNA2"][m],
    freq,
)
tf = [cal_apply.POOLED] * 5
va, fa = cal_apply.apply(
    ones.copy(), *args, rt, interp="linear", direction="corrupt", table_fields=tf
)
vb, fb = cal_apply.apply(
    ones.copy(), *args, ct, interp="linear", direction="corrupt", table_fields=tf
)
# cross-hand X-Y phase of the chain: arg(J_pX J_qY^*) ; between arms per channel, median over baselines
r = va[..., 1].astype(complex) / vb[..., 1].astype(complex)
ok = ~fa[..., 1] & ~fb[..., 1]
z = np.where(ok, r / np.abs(r), np.nan)
chain = np.degrees(np.angle(np.nanmedian(z.real, 0) + 1j * np.nanmedian(z.imag, 0)))
coh = np.nanmean(z, 0)  # coherent mean over baselines
coh_phase, coh_amp = (
    np.degrees(np.angle(coh)),
    np.abs(coh),
)  # amp 1 = every baseline the same
bl_abs = np.nanmedian(np.degrees(np.abs(np.angle(z))), 0)  # per-baseline |phase| median
nu, pr, pc = np.load("xf.npy")
dxf = (pr - pc + 180) % 360 - 180
okc = np.isfinite(dxf) & np.isfinite(chain)
res = {}
for lab, sel in (
    ("all", okc),
    ("925-962", okc & (nu > 925e6) & (nu < 962e6)),
    ("571-580", okc & (nu > 571e6) & (nu < 580e6)),
    ("580-925", okc & (nu > 580e6) & (nu < 925e6)),
):
    a, b = dxf[sel], chain[sel]
    s1 = np.degrees(np.abs(np.angle(np.exp(1j * np.radians(a + b)))))
    s2 = np.degrees(np.abs(np.angle(np.exp(1j * np.radians(a - b)))))
    res[lab] = {
        "n": int(sel.sum()),
        "median_abs_dXf": float(np.median(np.abs(a))),
        "median_abs_chain": float(np.median(np.abs(b))),
        "median_abs(dXf+chain)": float(np.median(s1)),
        "median_abs(dXf-chain)": float(np.median(s2)),
        "median_abs_coherent_phase": float(np.median(np.abs(coh_phase[sel]))),
        "median_coherence": float(np.median(coh_amp[sel])),
        "median_per_baseline_abs_phase": float(np.median(bl_abs[sel])),
        "p95_per_baseline_abs_phase": float(np.percentile(bl_abs[sel], 95)),
    }
    print(lab, res[lab])
Path("xfchain.json").write_text(json.dumps(res, indent=1))
