# SPDX-License-Identifier: MIT
"""E2-N's predicted dirty-peak loss at the 6144^2 x 2" half-width (1.707 deg),
GeMClean's formula (16 azimuths, research/gate3c-averaging.md) on E2-N's own
UVW and FLAG after apply: natural (the guard's) and Briggs 0.5 MF weights for
n = 2; natural for n = 2..8 with E2-N's width / 4 as a 4,096-channel proxy.

    python e2n_halfwidth.py GEOM.npz OUT.json
"""

import json
import math
import sys
from pathlib import Path

import numpy as np
from rang import core_weights as cw

C = 299_792_458.0


def dn(n, x):
    s = np.sin(np.pi * x)
    small = np.abs(s) < 1e-12
    return np.where(small, 1.0, np.sin(n * np.pi * x) / (n * np.where(small, 1.0, s)))


def peak(uvw, w, n, dnu, r):
    nw = math.sqrt(1 - r * r) - 1
    acc = 0.0
    for k in range(16):
        phi = 2 * math.pi * k / 16
        tau = (
            uvw[:, 0] * r * math.cos(phi)
            + uvw[:, 1] * r * math.sin(phi)
            + uvw[:, 2] * nw
        )
        acc += float((w * dn(n, tau * dnu / C)).sum() / w.sum())
    return acc / 16


g = np.load(sys.argv[1])
uvw, frow, nchan = g["uvw"], g["flag_row"], int(g["nchan"])
dnu = float(np.abs(g["width"]).mean())
flag = np.unpackbits(g["flag_xx"], axis=1)[:, :nchan].astype(bool)
flag |= np.unpackbits(g["flag_yy"], axis=1)[:, :nchan].astype(bool)
flag |= frow[:, None]
good = (~flag).astype(np.float32)
del flag
r = 0.5 * 6144 * 2 * math.pi / (180 * 3600)
nat = good.sum(axis=1).astype(np.float64)
out = {"half_width_deg": math.degrees(r), "natural": {}, "proxy_4096ch_natural": {}}
for n in (2, 4, 8):
    out["natural"][n] = 1 - peak(uvw, nat, n, dnu, r)
for n in range(2, 9):
    out["proxy_4096ch_natural"][n] = 1 - peak(uvw, nat, n, dnu / 4, r)
wa = good.reshape(len(uvw), nchan // 2, 2).sum(axis=2)
fa = g["freq"].reshape(-1, 2).mean(axis=1)
pad = cw.padded_size(6144)
res = cw.imaging_weights(uvw, cw.wsclean_wavelengths(fa), wa, ~frow, "briggs", 0.5, pad, pad,
                         cw.pixel_scale_radians(2.0), return_grid=False)  # fmt: skip
wb = (wa * res["weights"]).sum(axis=1).astype(np.float64)
out["briggs_n2"] = 1 - peak(uvw, wb, 2, dnu, r)
Path(sys.argv[2]).write_text(json.dumps(out, indent=1), encoding="utf-8")
print(json.dumps(out, indent=1))
