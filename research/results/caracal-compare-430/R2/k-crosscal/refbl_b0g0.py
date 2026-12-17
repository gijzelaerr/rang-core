# Read-only: unflagged share of each antenna's baseline to the refant m000 on the bandpass calibrator,
# per 60 s K1 interval, in a saved flag version of K's calibrator MS (R2).
import sys

import casacore.tables as T
import numpy as np

ms, ver = sys.argv[1], sys.argv[2]
t = T.table(ms, ack=False)
names = list(T.table(ms + "/ANTENNA", ack=False).getcol("NAME"))
bp = list(T.table(ms + "/FIELD", ack=False).getcol("NAME")).index("J1939-6342")
fid = t.getcol("FIELD_ID")
a1 = t.getcol("ANTENNA1")
a2 = t.getcol("ANTENNA2")
tm = t.getcol("TIME")
sel = np.where((fid == bp) & ((a1 == 0) ^ (a2 == 0)))[0]
fv = T.table(ms + ".flagversions/flags." + ver, ack=False)
other = np.where(a1[sel] == 0, a2[sel], a1[sel])
t0 = tm[sel].min()
iv = ((tm[sel] - t0) // 60).astype(int)
B = T.table(sys.argv[3], ack=False)
bf = np.zeros((len(names), B.getcol("FLAG").shape[1]), bool)
bf[B.getcol("ANTENNA1")] = B.getcol("FLAG")[:, :, 0]
G = T.table(sys.argv[4], ack=False)
gf = np.zeros(len(names), bool)
gf[G.getcol("ANTENNA1")] = G.getcol("FLAG")[:, 0, 0]
un = np.array(
    [
        np.mean(
            ~fv.getcell("FLAG", int(r))[:, 0]
            & ~bf[0]
            & ~bf[a1[r] + a2[r]]
            & ~gf[a1[r] + a2[r]]
        )
        for r in sel
    ]
)
dead = {
    1,
    2,
    3,
    4,
    5,
    6,
    7,
    8,
    9,
    10,
    11,
    12,
    13,
    14,
    15,
    16,
    17,
    18,
    19,
    20,
    21,
    22,
    23,
    24,
    25,
    26,
    27,
    28,
    29,
    30,
    31,
    33,
    34,
    35,
    36,
    37,
    38,
    39,
    40,
    41,
    45,
    52,
}
res = []
for x in range(1, len(names)):
    m = other == x
    per = [
        un[m & (iv == k)].mean() if np.any(m & (iv == k)) else np.nan
        for k in range(iv.max() + 1)
    ]
    res.append((x, un[m].mean(), np.nanmax(per)))
print(ver, "AND B0/G0 unflagged; intervals", iv.max() + 1)
for lab, grp in (
    ("K1-flagged(42)", [r for r in res if r[0] in dead]),
    ("K1-kept(19)", [r for r in res if r[0] not in dead]),
):
    u = np.array([r[1] for r in grp])
    print(
        f" {lab}: unflagged share on baseline to m000 median {np.median(u):.3f} min {u.min():.3f} max {u.max():.3f}; zero in every interval: {sum(r[2] == 0 for r in grp)}"
    )
print(" per ant:", " ".join(f"{names[x]}:{u:.3f}" for x, u, _ in res))
