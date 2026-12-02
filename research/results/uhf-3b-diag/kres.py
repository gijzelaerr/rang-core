"""Residual delay left in each arm's B phase (the linear phase slope B absorbed after K)."""

import sys

import numpy as np

sys.path.insert(0, "/home/gijs/Worktrees/rang/uhf-gate/python")
from rang import core_ms
from rang.formats import caltable

R = "/home/gijs/rang-data/outputs/uhf-gate-20261126/D/R"
MS = "/home/gijs/rang-data/outputs/uhf-gate-20261126/D/1752418159.ms"
with core_ms.open_table(MS + "/SPECTRAL_WINDOW") as t:
    nu = t.getcol("CHAN_FREQ")[0]
x = (nu - nu.mean()) * 1e-9


def slopes(B, F, clean=None):
    s = np.full(B.shape[0:1] + (2,), np.nan)
    for a in range(B.shape[0]):
        for p in range(2):
            m = ~F[a, :, p]
            if clean is not None:
                m &= clean
            if m.sum() < 50:
                continue
            ph = np.unwrap(np.angle(B[a, m, p]))
            A = np.vstack([x[m], np.ones(m.sum())]).T
            c, *_ = np.linalg.lstsq(A, ph, rcond=None)
            s[a, p] = c[0] / (2 * np.pi)
    return s


br = caltable.read(f"{R}/rang-run/calibrate/B")
bc = caltable.read(f"{R}/casa/tables/B")
kr = caltable.read(f"{R}/rang-run/calibrate/K")
kc = caltable.read(f"{R}/casa/tables/K")
sc = np.asarray(br.column("SCAN_NUMBER"))
u = np.unique(sc)
clean = ((nu > 580e6) & (nu < 925e6)) | ((nu > 965e6) & (nu < 1080e6))
out = {}


def st(v):
    v = np.abs(v[np.isfinite(v)])
    return {
        "median": float(np.median(v)),
        "p95": float(np.percentile(v, 95)),
        "mean_signed": None,
    }


for lab, cl in (("all", None), ("clean", clean)):
    sC = slopes(bc.params, bc.flags, cl)
    for i, s in enumerate(u):
        sR = slopes(br.params[sc == s], br.flags[sc == s], cl)
        ksc = np.asarray(kr.column("SCAN_NUMBER")) == s
        dK = kr.params[ksc, 0, :].real - kc.params[ksc, 0, :].real
        tr = kr.params[ksc, 0, :].real + sR
        tc = kc.params[ksc, 0, :].real + sC  # "total delay" K + B slope
        for p in range(2):
            print(
                f"{lab} scan {s} pol {p}: |B slope| rang med {np.nanmedian(abs(sR[:, p])):.4f} p95 {np.nanpercentile(abs(sR[:, p]), 95):.4f} | casa(comb) med {np.nanmedian(abs(sC[:, p])):.4f} p95 {np.nanpercentile(abs(sC[:, p]), 95):.4f} || signed mean rang {np.nanmean(sR[:, p]):+.4f} casa {np.nanmean(sC[:, p]):+.4f} | total-delay diff rang-casa med {np.nanmedian(abs(tr[:, p] - tc[:, p])):.4f} p95 {np.nanpercentile(abs(tr[:, p] - tc[:, p]), 95):.4f} (K diff med {np.median(abs(dK[:, p])):.4f})"
            )
