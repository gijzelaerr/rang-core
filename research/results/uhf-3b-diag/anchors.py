import sys

import numpy as np

sys.path.insert(0, "/home/gijs/Worktrees/rang/uhf-gate/python")
from rang import core_ms
from rang.formats import caltable

R = "/home/gijs/rang-data/outputs/uhf-gate-20261126/D/R"
MS = "/home/gijs/rang-data/outputs/uhf-gate-20261126/D/1752418159.ms"
with core_ms.open_table(MS + "/SPECTRAL_WINDOW") as t:
    nu = t.getcol("CHAN_FREQ")[0]
br = caltable.read(f"{R}/rang-run/calibrate/B")
bc = caltable.read(f"{R}/casa/tables/B")
sc = br.column("SCAN_NUMBER")
u = np.unique(sc)
Fr = [br.flags[sc == s] for s in u]
Pr = [br.params[sc == s] for s in u]
Sr = [np.asarray(br.snr)[sc == s] for s in u]
Fc, Pc, Sc = bc.flags, bc.params, np.asarray(bc.snr)
gr = [f.all(axis=(0, 2)) for f in Fr]
gc = Fc.all(axis=(0, 2))
for lo, hi in ((540, 585), (918, 970), (1040, 1090)):
    m = np.where((nu >= lo * 1e6) & (nu < hi * 1e6))[0]
    print(f"== {lo}-{hi} MHz")
    # contiguous all-flagged runs per arm
    for lab, g in (("rang s1", gr[0]), ("rang s2", gr[1]), ("casa", gc)):
        idx = m[g[m]]
        runs = np.split(idx, np.where(np.diff(idx) > 1)[0] + 1) if idx.size else []
        print(
            f"   {lab}: all-flagged runs",
            [
                (
                    int(r[0]),
                    int(r[-1]),
                    round(nu[r[0]] / 1e6, 2),
                    round(nu[r[-1]] / 1e6, 2),
                )
                for r in runs
                if r.size
            ],
        )
    # channels inside 925-962 not all-flagged
    for lab, f in (("rang s1", Fr[0]), ("rang s2", Fr[1]), ("casa", Fc)):
        part = m[(~f[:, m].all(axis=(0, 2))) & (f[:, m].any(axis=(0, 2)))]
        print(
            f"   {lab}: partly flagged channels n {part.size}",
            [(int(c), round(nu[c] / 1e6, 2), int((~f[:, c]).sum())) for c in part[:12]],
        )
    # one-arm solutions: (ant, chan, pol) unflagged in rang s1 but flagged in casa and vice versa
    a_only = np.argwhere(~Fr[0][:, m] & Fc[:, m])
    c_only = np.argwhere(Fr[0][:, m] & ~Fc[:, m])
    print(f"   unflagged rang-s1-only cells {len(a_only)}, casa-only {len(c_only)}")
    for a, j, p in a_only[:8]:
        ch = m[j]
        print(
            f"     rang-only ant {a} ch {ch} {nu[ch] / 1e6:.2f} pol {p} rang SNR {Sr[0][a, ch, p]:.1f} |B| {abs(Pr[0][a, ch, p]):.3f}"
        )
    for a, j, p in c_only[:8]:
        ch = m[j]
        print(
            f"     casa-only ant {a} ch {ch} {nu[ch] / 1e6:.2f} pol {p} casa SNR {Sc[a, ch, p]:.1f} |B| {abs(Pc[a, ch, p]):.3f}"
        )
# B rel max 2.0 location
ok = ~Fr[0] & ~Fc
rel = np.where(ok, np.abs(Pr[0] - Pc) / np.abs(Pc), 0)
for k in np.argsort(rel.ravel())[::-1][:6]:
    a, ch, p = np.unravel_index(k, rel.shape)
    print(
        f"B s1 vs casa max: ant {a} ch {ch} {nu[ch] / 1e6:.2f} MHz pol {p} rel {rel[a, ch, p]:.3f} rang {Pr[0][a, ch, p]:.3f} snr {Sr[0][a, ch, p]:.1f} | casa {Pc[a, ch, p]:.3f} snr {Sc[a, ch, p]:.1f} | rang s2 {Pr[1][a, ch, p]:.3f} flag {Fr[1][a, ch, p]}"
    )
# flags differ: where
d = Fr[0] != Fc
print(
    "flags differ s1 vs casa:",
    int(d.sum()),
    "by band:",
    {
        f"{lo}-{hi}": int(d[:, (nu >= lo * 1e6) & (nu < hi * 1e6)].sum())
        for lo, hi in ((544, 580), (580, 925), (925, 962), (962, 1050), (1050, 1088))
    },
)
print(
    "  of which rang flags & casa not:",
    int((Fr[0] & ~Fc).sum()),
    " casa flags & rang not:",
    int((~Fr[0] & Fc).sum()),
)
print(
    "  rang flagged where casa unflagged: casa SNR median",
    float(np.median(Sc[Fr[0] & ~Fc])) if (Fr[0] & ~Fc).any() else None,
)
print(
    "  casa flagged where rang unflagged: rang SNR median",
    float(np.median(Sr[0][~Fr[0] & Fc])) if (~Fr[0] & Fc).any() else None,
)
