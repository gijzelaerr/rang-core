"""Scorer composite on a few times with B flags made common (table-level emulations, post hoc):
U   = both arms' B flagged where any of rang s1, rang s2, CASA is flagged (same anchors for the frequency fill)
UM  = U plus rang's two scan rows replaced by their mean (emulated combine='scan')
UMR = UM plus every channel where the refant m022 is flagged in any row (CASA's 180-degree channels)"""

import copy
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
fcal, gcal = names.index("J1939-6342"), names.index("J1609+2641")
rd = lambda a, n: caltable.read(
    f"{R}/rang-run/calibrate/{n}" if a == "r" else f"{R}/casa/tables/{n}"
)
Br, Bc = rd("r", "B"), rd("c", "B")
sc = Br.column("SCAN_NUMBER")
u = np.unique(sc)
i1, i2 = np.where(sc == u[0])[0], np.where(sc == u[1])[0]
Fu = Br.flags[i1] | Br.flags[i2] | Bc.flags  # (ant, chan, pol)
refbad = (
    Br.flags[i1][21].any(-1) | Br.flags[i2][21].any(-1) | Bc.flags[21].any(-1)
)  # channels without m022


def setB(t, rows, P, F):
    t = copy.deepcopy(t)
    for k, r in enumerate(rows):
        if P is not None:
            t.main["CPARAM"][r] = P[k].astype(np.complex64)
        t.main["FLAG"][r] = F[k]
    return t


mean = np.where(
    Br.flags[i1],
    Br.params[i2],
    np.where(Br.flags[i2], Br.params[i1], 0.5 * (Br.params[i1] + Br.params[i2])),
)
FuR = Fu | refbad[None, :, None]
V = {}
V["U"] = (setB(setB(Br, i1, None, Fu), i2, None, Fu), setB(Bc, range(63), None, Fu))
V["UM"] = (setB(setB(Br, i1, mean, Fu), i2, mean, Fu), V["U"][1])
V["UMR"] = (
    setB(setB(Br, i1, mean, FuR), i2, mean, FuR),
    setB(Bc, range(63), None, FuR),
)
print(
    "channels without m022 in some row:",
    int(refbad.sum()),
    "channels flagged for all antennas under U:",
    int(Fu.all(axis=(0, 2)).sum()),
)
out = {}
for which in ("fcal", "gcal"):
    fid = fcal if which == "fcal" else gcal
    terms = ("K", "G") if which == "fcal" else ("K", "F")
    tf = [cal_apply.POOLED] * 3 if which == "fcal" else [fcal, gcal, fcal]
    rt = [rd("r", n) for n in terms]
    ct = [rd("c", n) for n in terms]
    rows = (c["FIELD_ID"] == fid) & (c["ANTENNA1"] != c["ANTENNA2"])
    times = np.unique(c["TIME"][rows])[::8][::4]
    acc = {v: [] for v in V}
    for t0 in times:
        m = rows & (c["TIME"] == t0)
        n = int(m.sum())
        ones = np.zeros((n, len(freq), 4), np.complex64)
        ones[..., 0] = ones[..., 3] = 1
        args = (
            np.zeros(ones.shape, bool),
            c["TIME"][m],
            c["ANTENNA1"][m],
            c["ANTENNA2"][m],
            freq,
        )
        for v, (bR, bC) in V.items():
            va, fa = cal_apply.apply(
                ones.copy(),
                *args,
                rt + [bR],
                interp="linear",
                direction="corrupt",
                table_fields=tf,
            )
            vb, fb = cal_apply.apply(
                ones.copy(),
                *args,
                ct + [bC],
                interp="linear",
                direction="corrupt",
                table_fields=tf,
            )
            a, b = (
                va[..., (0, 3)].astype(np.complex128),
                vb[..., (0, 3)].astype(np.complex128),
            )
            ok = ~fa[..., (0, 3)] & ~fb[..., (0, 3)] & (np.abs(b) > 0)
            acc[v].append(
                (np.abs(a - b) / np.where(np.abs(b) > 0, np.abs(b), 1))[ok][::7]
            )
    for v, xs in acc.items():
        x = np.concatenate(xs)
        out[f"{which} {v}"] = {
            "n_sampled": int(x.size),
            "median": float(np.median(x)),
            "p95": float(np.percentile(x, 95)),
            "max": float(x.max()),
        }
        print(which, v, out[f"{which} {v}"], flush=True)
Path("comp5.json").write_text(json.dumps(out, indent=1))
