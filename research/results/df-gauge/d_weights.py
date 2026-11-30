# SPDX-License-Identifier: MIT
"""Read only: on UHF run D, field 0 (J1939-6342), its first scan, every
16th channel. Do WEIGHT_SPECTRUM and FLAG differ between XX and YY, and
how far does M_YY / M_XX of the per-baseline time average of the lsm model
(D's catalogue, predicted here: D's MS no longer has MODEL_DATA; XX = YY = I)
depart from one value when each correlation is averaged with its own
weight, against one weight shared by the correlations?"""
import json
import os
import sys

import numpy as np
from rang import core, core_ms
from rang.formats import sky

ms, lsm, out = sys.argv[1:4]
with core_ms.open_table(os.path.join(ms, "FIELD")) as t:
    centre = np.asarray(t.getcol("PHASE_DIR"), np.float64)[0].reshape(-1)[:2]
with core_ms.open_table(os.path.join(ms, "SPECTRAL_WINDOW")) as t:
    freq = np.asarray(t.getcol("CHAN_FREQ"), np.float64)[0][::16]
with core_ms.open_table(ms) as t:
    f = np.asarray(t.getcol("FIELD_ID"))
    s = np.asarray(t.getcol("SCAN_NUMBER"))
    idx = np.flatnonzero((f == 0) & (s == s[f == 0].min()))
    r0, n = int(idx[0]), int(idx[-1] - idx[0] + 1)
    sel = idx - r0
    a1 = np.asarray(t.getcol("ANTENNA1", r0, n))[sel]
    a2 = np.asarray(t.getcol("ANTENNA2", r0, n))[sel]
    uvw = np.asarray(t.getcol("UVW", r0, n), np.float64)[sel]
    flr = np.asarray(t.getcol("FLAG_ROW", r0, n))[sel]
    ws_, fs_ = [], []
    for b in range(0, n, 4000):
        k = min(4000, n - b)
        ws_.append(np.asarray(t.getcol("WEIGHT_SPECTRUM", r0 + b, k))[:, ::16])
        fs_.append(np.asarray(t.getcol("FLAG", r0 + b, k))[:, ::16])
    w = np.concatenate(ws_)[sel]
    fl = np.concatenate(fs_)[sel]
    del ws_, fs_
vis = core.predict_components(uvw, freq, **sky.components(sky.load_any(lsm), tuple(centre)))
m = np.zeros(w.shape, np.complex64)
m[..., 0] = m[..., 3] = vis.astype(np.complex64)
del vis
res = {
    "ms": ms, "scan_rows": int(len(sel)), "channels_read": int(m.shape[1]),
    "weight_xx_ne_yy_fraction": float((w[..., 0] != w[..., 3]).mean()),
    "weight_yy_over_xx_pct": np.percentile(
        (w[..., 3] / np.where(w[..., 0] > 0, w[..., 0], np.nan))[w[..., 0] > 0], [1, 50, 99]
    ).tolist(),
    "flag_xx_ne_yy_fraction": float((fl[..., 0] != fl[..., 3]).mean()),
}
used = ~fl & ~flr[:, None, None] & (w > 0)
ub, inv = np.unique(a1.astype(np.int64) * 1000 + a2, return_inverse=True)


def avg(weights):
    num = np.zeros((len(ub),) + m.shape[1:], complex)
    den = np.zeros((len(ub),) + m.shape[1:])
    np.add.at(num, inv, weights * m)
    np.add.at(den, inv, weights)
    return num, den


def spread(num, den):
    ok = (den[..., 0] > 0) & (den[..., 3] > 0) & (np.abs(num[..., 0]) > 0)
    rho = (num[..., 3][ok] / den[..., 3][ok]) / (num[..., 0][ok] / den[..., 0][ok])
    r0 = np.median(rho.real) + 1j * np.median(rho.imag)
    dev = float(np.abs(rho - r0).max())
    return {"cells": int(ok.sum()), "max_dev": dev,
            "p99_dev": float(np.percentile(np.abs(rho - r0), 99)),
            "degenerate_at_1e-6": dev <= 1e-6}


res["own_weights"] = spread(*avg(np.where(used, w, 0.0)))
both = used[..., 0] & used[..., 3]
ws = np.where(both, 0.5 * (w[..., 0] + w[..., 3]), 0.0)[..., None] * np.ones(4)
res["shared_weight"] = spread(*avg(ws))
json.dump(res, open(out, "w"), indent=1)
print(json.dumps(res, indent=1))
