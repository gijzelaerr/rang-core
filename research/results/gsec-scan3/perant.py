import sys

import numpy as np
from rang.core_ms import open_table

ms, npz = sys.argv[1:3]
z = np.load(npz)
shape = tuple(z["shape"])
t = open_table(ms)
f = t.getcol("FIELD_ID")
sc = t.getcol("SCAN_NUMBER")
rows = np.flatnonzero((f == 2) & np.isin(sc, [3, 5]))
cur = t.getcol("FLAG")[rows]
a1 = z["a1"]
a2 = z["a2"]
s = sc[rows]
post = np.unpackbits(z["post_all"])[: np.prod(shape)].reshape(shape).astype(bool)
pre = np.unpackbits(z["pre_all"])[: np.prod(shape)].reshape(shape).astype(bool)
print(
    "ant: flagged fraction (XX) in scan3 / scan5 on baselines to that antenna: pre | dev-smoke flag stage | D flag stage"
)
for ant in [0, 5, 12, 21, 44, 45, 49, 51, 52, 54, 57, 58, 61, 62]:
    line = f"{ant:2d}"
    for scan in (3, 5):
        r = (s == scan) & ((a1 == ant) | (a2 == ant)) & (a1 != a2)
        line += f" | s{scan} {pre[r][..., 0].mean():.2f} {cur[r][..., 0].mean():.2f} {post[r][..., 0].mean():.2f}"
    print(line)
# channels: fraction flagged per channel, scan 3, long baselines to ant 44
r = (s == 3) & ((a1 == 44) | (a2 == 44)) & (a1 != a2)
print("ant44 scan3 per-channel flagged frac, dev-smoke vs D (every 8th channel):")
print(np.round(cur[r][..., 0].mean(0)[::8], 2))
print(np.round(post[r][..., 0].mean(0)[::8], 2))
