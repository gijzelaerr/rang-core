"""After emulated B combine (rang B = mean of its scan rows), how much of the composite left is a per-antenna
delay + phase (K-like) in the rang/CASA gain ratio? Tables only, at each scan's solution time, B-solved channels."""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, "/home/gijs/Worktrees/rang/uhf-gate/python")
from rang import core_ms
from rang.formats import caltable

R = "/home/gijs/rang-data/outputs/uhf-gate-20261126/D/R"
MS = "/home/gijs/rang-data/outputs/uhf-gate-20261126/D/1752418159.ms"
with core_ms.open_table(MS + "/SPECTRAL_WINDOW") as t:
    nu = t.getcol("CHAN_FREQ")[0]
T = {
    (a, n): caltable.read(
        f"{R}/rang-run/calibrate/{n}" if a == "r" else f"{R}/casa/tables/{n}"
    )
    for a in "rc"
    for n in ("K", "G", "B")
}
nref = T["r", "K"].k_reference_frequency(0)


def sel(t, s):
    sc = np.asarray(t.column("SCAN_NUMBER"))
    u = np.unique(sc)
    return sc == u[min(s, len(u) - 1)]


Br = T["r", "B"]
B1, B2 = Br.params[sel(Br, 0)].astype(complex), Br.params[sel(Br, 1)].astype(complex)
F1, F2 = Br.flags[sel(Br, 0)], Br.flags[sel(Br, 1)]
Bm = np.where(F1, B2, np.where(F2, B1, 0.5 * (B1 + B2)))
Fm = F1 & F2
Bc, Fc = T["c", "B"].params.astype(complex), T["c", "B"].flags
iu = np.triu_indices(63, 1)
x = (nu - nref) * 1e-9
out = {}


def st(v):
    v = v[np.isfinite(v)]
    return {
        "n": int(v.size),
        "median": float(np.median(v)),
        "p95": float(np.percentile(v, 95)),
    }


for s in (0, 1):

    def J(a, B):
        k = T[a, "K"].params[sel(T[a, "K"], s), 0, :].real.astype(float)  # noqa: B023
        g = T[a, "G"].params[sel(T[a, "G"], s), 0, :].astype(complex)  # noqa: B023
        return (
            np.exp(2j * np.pi * k[:, None, :] * (nu[None, :, None] - nref) * 1e-9)
            * g[:, None, :]
            * B
        )

    for lab, Brr, Frr in (
        ("as_run", B1 if s == 0 else B2, F1 if s == 0 else F2),
        ("B_mean", Bm, Fm),
    ):
        r = J("r", Brr) / J("c", Bc)
        f = Frr | Fc
        comp = np.abs(r[iu[0]] * np.conj(r[iu[1]]) - 1)
        cf = f[iu[0]] | f[iu[1]]
        # remove per-antenna, per-hand delay + phase from the ratio (lstsq on unwrapped phase)
        rr = r.copy()
        for a in range(63):
            for p in range(2):
                m = ~f[a, :, p]
                if m.sum() < 10:
                    continue
                ph = np.unwrap(np.angle(r[a, m, p]))
                A = np.vstack([x[m], np.ones(m.sum())]).T
                c, *_ = np.linalg.lstsq(A, ph, rcond=None)
                rr[a, :, p] = r[a, :, p] * np.exp(-1j * (c[0] * x + c[1]))
        comp2 = np.abs(rr[iu[0]] * np.conj(rr[iu[1]]) - 1)
        # amplitude-only and phase-only parts after the removal
        amp = np.abs(rr)
        ca = np.abs(amp[iu[0]] * amp[iu[1]] - 1)
        out[f"scan{s} {lab}"] = st(np.where(cf, np.nan, comp))
        out[f"scan{s} {lab} delay+phase removed"] = st(np.where(cf, np.nan, comp2))
        out[f"scan{s} {lab} delay+phase removed, amplitude part"] = st(
            np.where(cf, np.nan, ca)
        )
for k, v in out.items():
    print(k, v)
Path("kleft.json").write_text(json.dumps(out, indent=1))
