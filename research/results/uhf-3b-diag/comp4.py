"""Scorer composite on a few times: all cells vs channels with a B solution, as run vs rang B = mean of its two scan rows."""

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
    c = {
        n: t.getcol(n)
        for n in ("TIME", "ANTENNA1", "ANTENNA2", "FIELD_ID", "SCAN_NUMBER")
    }
with core_ms.open_table(MS + "/SPECTRAL_WINDOW") as t:
    freq = t.getcol("CHAN_FREQ")[0]
with core_ms.open_table(MS + "/FIELD") as t:
    names = [str(n) for n in t.getcol("NAME")]
fcal, gcal = names.index("J1939-6342"), names.index("J1609+2641")
rd = lambda a, n: caltable.read(
    f"{R}/rang-run/calibrate/{n}" if a == "r" else f"{R}/casa/tables/{n}"
)
Br = rd("r", "B")
Bc = rd("c", "B")
gapr = Br.flags.all(axis=(0, 2))
gapc = Bc.flags.all(axis=(0, 2))
solved = ~(gapr | gapc)
print(
    "channels with a B solution in both arms:",
    int(solved.sum()),
    "gap-filled:",
    int((~solved).sum()),
)
# rang B with both scan rows replaced by their mean (emulated combine='scan')
Bm = copy.deepcopy(Br)
sc = Br.column("SCAN_NUMBER")
u = np.unique(sc)
P = Br.params.astype(np.complex64)
F = Br.flags
i1, i2 = np.where(sc == u[0])[0], np.where(sc == u[1])[0]
w1, w2 = (~F[i1]).astype(np.float32), (~F[i2]).astype(np.float32)
mean = (w1 * P[i1] + w2 * P[i2]) / np.maximum(w1 + w2, 1)
mf = F[i1] & F[i2]
pname = "CPARAM"
for k, (a, b) in enumerate(zip(i1, i2)):
    Bm.main[pname][a] = mean[k].astype(np.complex64)
    Bm.main[pname][b] = mean[k].astype(np.complex64)
    Bm.main["FLAG"][a] = mf[k]
    Bm.main["FLAG"][b] = mf[k]
assert np.allclose(Bm.params[i1], mean)
out = {}
for which in ("fcal", "gcal"):
    fid = fcal if which == "fcal" else gcal
    terms = ("K", "G", "B") if which == "fcal" else ("K", "F", "B")
    tf = [cal_apply.POOLED] * 3 if which == "fcal" else [fcal, gcal, fcal]
    ct = [rd("c", n) for n in terms]
    variants = {"as_run": [rd("r", n) for n in terms]}
    variants["rangB_mean"] = variants["as_run"][:2] + [Bm]
    rows = (c["FIELD_ID"] == fid) & (c["ANTENNA1"] != c["ANTENNA2"])
    times = np.unique(c["TIME"][rows])[::8][::4]
    acc = {(v, s): [] for v in variants for s in ("all", "solved")}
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
        vb, fb = cal_apply.apply(
            ones.copy(),
            *args,
            ct,
            interp="linear",
            direction="corrupt",
            table_fields=tf,
        )
        b = vb[..., (0, 3)].astype(np.complex128)
        for v, tabs in variants.items():
            va, fa = cal_apply.apply(
                ones.copy(),
                *args,
                tabs,
                interp="linear",
                direction="corrupt",
                table_fields=tf,
            )
            a = va[..., (0, 3)].astype(np.complex128)
            ok = ~fa[..., (0, 3)] & ~fb[..., (0, 3)] & (np.abs(b) > 0)
            rel = np.abs(a - b) / np.where(np.abs(b) > 0, np.abs(b), 1)
            acc[v, "all"].append(rel[ok][::7])
            acc[v, "solved"].append(rel[:, solved][ok[:, solved]][::7])
        print(which, t0, flush=True)
    for (v, s), xs in acc.items():
        x = np.concatenate(xs)
        out[f"{which} {v} {s}"] = {
            "n_sampled": int(x.size),
            "median": float(np.median(x)),
            "p95": float(np.percentile(x, 95)),
            "max": float(x.max()),
        }
        print(which, v, s, out[f"{which} {v} {s}"], flush=True)
    out[f"{which} times"] = len(times)
Path("comp4.json").write_text(json.dumps(out, indent=1))
