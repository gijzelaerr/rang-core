import sys

import numpy as np

sys.path.insert(0, "/home/gijs/Worktrees/rang/uhf-gate/python")
from rang import core_ms
from rang.formats import caltable

R = "/home/gijs/rang-data/outputs/uhf-gate-20261126/D/R"
MS = "/home/gijs/rang-data/outputs/uhf-gate-20261126/D/1752418159.ms"
with core_ms.open_table(MS + "/SPECTRAL_WINDOW") as t:
    nu = t.getcol("CHAN_FREQ")[0]


def rd(arm, n):
    return caltable.read(
        f"{R}/rang-run/calibrate/{n}" if arm == "r" else f"{R}/casa/tables/{n}"
    )


def st(x):
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    return (
        f"n {x.size} med {np.median(x):.4g} p95 {np.percentile(x, 95):.4g} max {x.max():.4g}"
        if x.size
        else "n 0"
    )


bands = [(544, 580), (580, 900), (900, 931), (931, 960), (960, 1050), (1050, 1088)]


def byband(chanval, label):
    for lo, hi in bands:
        m = (nu >= lo * 1e6) & (nu < hi * 1e6)
        print(f"   {label} {lo}-{hi} MHz: {st(chanval[m])}")


# ---- Xf
xr, xc = rd("r", "Xf"), rd("c", "Xf")
print(
    "Xf antennas identical across rows? rang",
    np.nanmax(
        np.abs(np.diff(np.where(xr.flags[:, :, 0], np.nan, xr.params[:, :, 0]), axis=0))
    ),
    "casa",
    np.nanmax(
        np.abs(np.diff(np.where(xc.flags[:, :, 0], np.nan, xc.params[:, :, 0]), axis=0))
    ),
)
vr = xr.params[0, :, 0].astype(complex)
vc = xc.params[0, :, 0].astype(complex)
ok = ~xr.flags[0, :, 0] & ~xc.flags[0, :, 0]
dx = np.degrees(np.abs(np.angle(vr / vc)))
dx[~ok] = np.nan
print("Xf diff all:", st(dx))
byband(dx, "Xf")
print("Xf |rang| amp", st(np.abs(vr[ok])), "|casa| amp", st(np.abs(vc[ok])))
bad = np.where(dx > 2)[0]
print("Xf channels >2 deg:", bad.size, "freq MHz ranges:")
if bad.size:
    br = np.split(bad, np.where(np.diff(bad) > 1)[0] + 1)
    for b in br[:60]:
        print(
            f"   ch {b[0]}-{b[-1]} {nu[b[0]] / 1e6:.2f}-{nu[b[-1]] / 1e6:.2f} MHz n {b.size} maxdiff {np.nanmax(dx[b]):.1f}"
        )
    print("   ... groups", len(br))
# Xf SNR from rang
snr = (
    np.asarray(xr.snr)[0, :, 0] if hasattr(xr, "snr") and not callable(xr.snr) else None
)
np.save(
    "xf.npy",
    np.stack(
        [
            nu,
            np.where(ok, np.angle(vr, deg=True), np.nan),
            np.where(ok, np.angle(vc, deg=True), np.nan),
        ]
    ),
)
# ---- B
br_, bc = rd("r", "B"), rd("c", "B")
sr = np.asarray(br_.column("SCAN_NUMBER"))
ar = np.asarray(br_.column("ANTENNA1"))
ac = np.asarray(bc.column("ANTENNA1"))
B1 = br_.params[sr == sr.min()]
B2 = br_.params[sr == sr.max()]
F1 = br_.flags[sr == sr.min()]
F2 = br_.flags[sr == sr.max()]
Bc = bc.params
Fc = bc.flags
ok1 = ~F1 & ~Fc
ok2 = ~F2 & ~Fc
ok12 = ~F1 & ~F2
rel = lambda a, b: np.abs(a - b) / np.abs(b)
print("B rang scan1 vs CASA comb:", st(rel(B1, Bc)[ok1]))
print("B rang scan2 vs CASA comb:", st(rel(B2, Bc)[ok2]))
print("B rang scan1 vs rang scan2:", st(rel(B1, B2)[ok12]))
Bm = np.where(F1, B2, np.where(F2, B1, 0.5 * (B1 + B2)))
Fm = F1 & F2
okm = ~Fm & ~Fc
print("B rang mean(scan1,2) vs CASA:", st(rel(Bm, Bc)[okm]))
print(
    "B flags: rang s1",
    int(F1.sum()),
    "s2",
    int(F2.sum()),
    "casa",
    int(Fc.sum()),
    "s1!=casa",
    int((F1 != Fc).sum()),
    "union s1s2 != casa",
    int(((F1 | F2) != Fc).sum()),
    "inter != casa",
    int(((F1 & F2) != Fc).sum()),
)
print(
    "B refant ANTENNA2 rang",
    np.unique(br_.column("ANTENNA2")),
    "casa",
    np.unique(bc.column("ANTENNA2")),
)
# per channel band breakdown of B scan1 vs casa, and mean vs casa
x = np.where(ok1, rel(B1, Bc), np.nan)
byband(np.nanmedian(x, axis=(0, 2)), "B s1-vs-casa per-chan median")
x = np.where(okm, rel(Bm, Bc), np.nan)
byband(np.nanmedian(x, axis=(0, 2)), "B mean-vs-casa per-chan median")
x = np.where(ok12, rel(B1, B2), np.nan)
byband(np.nanmedian(x, axis=(0, 2)), "B s1-vs-s2 per-chan median")
