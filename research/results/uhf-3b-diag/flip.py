import sys

import numpy as np

sys.path.insert(0, "/home/gijs/Worktrees/rang/uhf-gate/python")
from rang.formats import caltable

R = "/home/gijs/rang-data/outputs/uhf-gate-20261126/D/R"
br = caltable.read(f"{R}/rang-run/calibrate/B")
bc = caltable.read(f"{R}/casa/tables/B")
sc = br.column("SCAN_NUMBER")
u = np.unique(sc)
P1, F1 = br.params[sc == u[0]], br.flags[sc == u[0]]
P2, F2 = br.params[sc == u[1]], br.flags[sc == u[1]]
Pc, Fc = bc.params, bc.flags


def ph(z, f):
    return np.where(f, np.nan, np.degrees(np.angle(z)))


for ch in list(range(2860, 2875)) + list(range(3144, 3156)) + [3170, 3195, 3220]:
    d1 = np.abs(ph(P1[:, ch] * np.conj(Pc[:, ch]), F1[:, ch] | Fc[:, ch]))
    flipped = int(np.nansum(d1 > 90))
    n = int(np.isfinite(d1).sum())
    print(
        f"ch {ch}: rang s1 vs casa: unflagged both {n:3d}, |dphase|>90 deg: {flipped:3d}, median |dphase| {np.nanmedian(d1) if n else np.nan:7.2f}; flagged rang s1 {int(F1[:, ch].sum())} s2 {int(F2[:, ch].sum())} casa {int(Fc[:, ch].sum())}"
    )
# continuity for ant 16 pol 0
for a, p in ((16, 0), (40, 0), (21, 0), (5, 0)):
    print("ant", a, "pol", p)
    for ch in (3140, 3147, 3148, 3149, 3150, 3151, 3160, 3170, 3190, 3200):
        print(
            f"   ch {ch}: rang s1 {P1[a, ch, p]:.3f}{'F' if F1[a, ch, p] else ' '}  s2 {P2[a, ch, p]:.3f}{'F' if F2[a, ch, p] else ' '}  casa {Pc[a, ch, p]:.3f}{'F' if Fc[a, ch, p] else ' '}"
        )
