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
out = {}


def st(x):
    x = np.asarray(x, float).ravel()
    x = x[np.isfinite(x)]
    return (
        {
            "n": int(x.size),
            "median": float(np.median(x)),
            "p95": float(np.percentile(x, 95)),
            "max": float(x.max()),
        }
        if x.size
        else {"n": 0}
    )


def pr(k, x):
    out[k] = st(x)
    s = out[k]
    print(
        f"{k}: n {s['n']} med {s.get('median', 0):.4g} p95 {s.get('p95', 0):.4g} max {s.get('max', 0):.4g}",
        flush=True,
    )


def sel(t, s):
    sc = np.asarray(t.column("SCAN_NUMBER"))
    u = np.unique(sc)
    return sc == u[min(s, len(u) - 1)]


def parts(a, s):
    K, G = T[a, "K"], T[a, "G"]
    k = K.params[sel(K, s), 0, :].real.astype(float)
    g = G.params[sel(G, s), 0, :].astype(complex)
    kph = np.exp(2j * np.pi * k[:, None, :] * (nu[None, :, None] - nref) * 1e-9)
    return kph, g[:, None, :], G.flags[sel(G, s)][:, 0, :][:, None, :]


Br = T["r", "B"]
B1 = Br.params[sel(Br, 0)].astype(complex)
B2 = Br.params[sel(Br, 1)].astype(complex)
F1 = Br.flags[sel(Br, 0)]
F2 = Br.flags[sel(Br, 1)]
Bc = T["c", "B"].params.astype(complex)
Fc = T["c", "B"].flags
# combined emulation: SNR-weighted complex mean where both unflagged
w1 = np.where(F1, 0, 1.0)
w2 = np.where(F2, 0, 1.0)
Bm = (w1 * np.nan_to_num(B1) + w2 * np.nan_to_num(B2)) / np.maximum(w1 + w2, 1)
Fm = F1 & F2
iu = np.triu_indices(63, 1)


def comp(Ja, Fa, Jb, Fb):
    r = Ja / Jb
    f = Fa | Fb
    c = np.abs(r[iu[0]] * np.conj(r[iu[1]]) - 1)
    cf = f[iu[0]] | f[iu[1]]
    return np.where(cf, np.nan, c)


for s in (0, 1):
    kr, gr, gfr = parts("r", s)
    kc, gc, gfc = parts("c", s)
    Bs, Fs = (B1, F1) if s == 0 else (B2, F2)
    Jc, Fcc = kc * gc * Bc, Fc | gfc
    pr(f"fcal scan{s} rang-as-run vs casa", comp(kr * gr * Bs, Fs | gfr, Jc, Fcc))
    pr(
        f"fcal scan{s} rang B=mean(scan B) vs casa",
        comp(kr * gr * Bm, Fm | gfr, Jc, Fcc),
    )
    # also: rang per-scan vs rang emulated combined (the size of the combine effect inside rang alone)
    pr(
        f"fcal scan{s} rang per-scan vs rang B=mean",
        comp(kr * gr * Bs, Fs | gfr, kr * gr * Bm, Fm | gfr),
    )
    # K-only effect: K ratio composite (what K's miss would do with nothing absorbing it)
    pr(
        f"fcal scan{s} K-only composite (rang K vs casa K)",
        comp(
            kr * np.ones_like(Bc),
            np.zeros_like(Fc),
            kc * np.ones_like(Bc),
            np.zeros_like(Fc),
        ),
    )
# bandpass change between scans as rang sees it: J1 vs J2 with each antenna's mean complex ratio removed
kr0, gr0, _ = parts("r", 0)
kr1, gr1, _ = parts("r", 1)
J1 = kr0 * B1
J2 = kr1 * B2
f = F1 | F2
r = J1 / J2
r = r / np.nanmedian(
    np.where(f, np.nan, r).real, axis=1, keepdims=True
)  # crude scalar removal
c = np.abs(r[iu[0]] * np.conj(r[iu[1]]) - 1)
cf = f[iu[0]] | f[iu[1]]
pr("rang K*B scan1 vs scan2 (scalar removed)", np.where(cf, np.nan, c))
Path("comp2.json").write_text(json.dumps(out, indent=1))
