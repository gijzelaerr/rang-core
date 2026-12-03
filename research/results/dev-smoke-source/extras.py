# SPDX-License-Identifier: MIT
"""Numbers of research/dev-smoke-source.md that the other scripts do not print:
extras.py SCRATCH OUT.json (A0's flags by baseline length, R's flags in the GSM
band, raw amplitudes over 1.5 km, net and absolute model flux)."""

import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits
from rang import core_ms

S, out = Path(sys.argv[1]), Path(sys.argv[2])
N, res = 74214, {}
t = core_ms.open_table(S / "fixtures/dev-smoke/dev-smoke.ms")
r0 = int(np.flatnonzero(t.getcol("FIELD_ID") == 3)[0])
F = np.load(S / "base/own/target-flag.npy")
length = np.linalg.norm(t.getcol("UVW", r0, len(F)), axis=1)
f = F[:, 184:188].mean((1, 2))
res["A0_flagged_184_187_by_length_m"] = {
    f"{lo}-{hi}": round(float(f[(length >= lo) & (length < hi)].mean()), 3)
    for lo, hi in ((1, 300), (300, 700), (700, 1500), (1500, 3000), (3000, 9000))
}
D = np.abs(t.getcol("DATA", r0, N, chans=slice(178, 200))[..., 0][length[:N] > 1500])
res["raw_median_abs_xx_over_1500m_chan178_199"] = np.median(D, 0).round(2).tolist()
r = core_ms.open_table(S / "R.ms")
g = np.zeros(256)
for s in range(0, N, 4096):
    k = min(4096, N - s)
    x = r.getcol("FLAG", s, k)[..., [0, 3]].reshape(k, 256, 4, 2)
    g += x.all(2).mean(2).sum(0)
res["R_flagged_chan182_195"] = (g[182:196] / N).round(3).tolist()
for a in ("R", "A0", "A1", "A2", "A3", "A4", "A5", "A6"):
    m = fits.getdata(S / "arms" / a / "image/ILTJ153010/image-MFS-model.fits")
    m = m.astype(float)
    res[f"model_net_abs_jy_{a}"] = [
        round(float(m.sum()), 3),
        round(float(abs(m).sum()), 3),
    ]
out.write_text(json.dumps(res, indent=1) + "\n")
print(json.dumps(res))
