# SPDX-License-Identifier: MIT
"""Tests 1, 2 and 4: vis.py SCRATCH OUT.json ARM...

The arms' target visibilities (XX, YY; first 300 s; arms.py's corr300.npy) against the
reference R's (dev-img-3k, averaged by 4): per baseline ratios, antenna gains, predicted
loss, thermal noise, and UVW / TIME / antennas / phase centre row by row."""

import json
import sys
from pathlib import Path

import numpy as np
from rang import core_ms

S, out, arms = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:]
N, NA = 74214, 64
r = core_ms.open_table(S / "R.ms")
smoke = core_ms.open_table(S / "fixtures/dev-smoke/dev-smoke.ms")
first = int(np.flatnonzero(smoke.getcol("FIELD_ID") == 3)[0])
res = {"equal_rows": {}}
for c in ("TIME", "ANTENNA1", "ANTENNA2", "UVW", "EXPOSURE", "SCAN_NUMBER"):
    res["equal_rows"][c] = bool(
        np.array_equal(r.getcol(c, 0, N), smoke.getcol(c, first, N))
    )
for name, p in (("R", S / "R.ms"), ("smoke", S / "fixtures/dev-smoke/dev-smoke.ms")):
    f = core_ms.open_table(p / "FIELD")
    res[f"phase_dir_{name}"] = np.asarray(f.getcol("PHASE_DIR"))[3].ravel().tolist()
    w = core_ms.open_table(p / "SPECTRAL_WINDOW")
    nu = np.asarray(w.getcol("CHAN_FREQ")).ravel()
    res[f"freq_{name}"] = [float(nu[0]), float(nu[-1]), len(nu)]
a1, a2 = r.getcol("ANTENNA1", 0, N), r.getcol("ANTENNA2", 0, N)
bl = a1 * NA + a2
cross = a1 != a2
uvd = np.hypot(*r.getcol("UVW", 0, N)[:, :2].T)

vr = np.empty((N, 256, 2), np.complex64)
wr = np.empty((N, 256, 2), np.float32)
for s in range(0, N, 4096):
    k = min(4096, N - s)
    d = r.getcol("CORRECTED_DATA", s, k)[..., [0, 3]].reshape(k, 256, 4, 2)
    w = ~r.getcol("FLAG", s, k)[..., [0, 3]].reshape(k, 256, 4, 2)
    n = w.sum(2)
    vr[s : s + k] = np.where(w, d, 0).sum(2) / np.maximum(n, 1)
    wr[s : s + k] = n


def thermal(v, w):
    """rms per component (Re or Im) of one cell, from adjacent-integration differences"""
    order = np.argsort(bl, kind="stable")
    v, w, b = v[order], w[order], bl[order]
    ok = (w[1:] & w[:-1]) & (b[1:] == b[:-1])[:, None, None]
    x = (v[1:] - v[:-1])[ok]
    return float(1.4826 * np.median(np.abs(x.real)) / np.sqrt(2))


def antenna_gains(m):
    """rank-1 fit m_pq ~ g_p conj(g_q) (off the diagonal), by alternating least squares"""
    g = np.ones(NA, complex)
    ok = m != 0
    for _ in range(500):
        num = (m * g[None, :]).sum(1)
        den = (ok * abs(g[None, :]) ** 2).sum(1)
        new = np.where(den > 0, num / np.maximum(den, 1e-30), 0)
        g = (g + new) / 2
    return g


res["arms"] = {}
for arm in arms:
    v = np.load(S / "arms" / arm / "corr300.npy")
    f = np.load(S / "arms" / arm / "flag300.npy")
    ok = ~f & cross[:, None, None]
    both = ok & (wr > 0)
    a = {"flagged_300s": float(f.mean()), "pol": {}}
    sig = thermal(v, ok)
    cells = int(ok.sum())
    a["vis_rms_per_component"] = sig
    a["cells_xx_yy"] = cells
    # Stokes I dirty image, natural weights: mean over the XX and YY cells
    a["image_sigma_natural"] = sig / np.sqrt(cells)
    z = np.where(ok, abs(v) ** 2, 0)
    for k, m in (("long", uvd > 700), ("short", uvd <= 700)):
        with np.errstate(all="ignore"):
            c = np.sqrt(z[m].sum((0, 2)) / ok[m].sum((0, 2)))
        a[f"chan_rms_{k}"] = [float(f"{x:.3g}") for x in np.nan_to_num(c)]
    ratios = []
    for p in range(2):
        x = np.where(both[..., p], v[..., p] * vr[..., p].conj(), 0).sum(1)
        y = np.where(both[..., p], abs(vr[..., p]) ** 2, 0).sum(1)
        nx = np.bincount(bl, x.real, NA * NA) + 1j * np.bincount(bl, x.imag, NA * NA)
        ny = np.bincount(bl, y, NA * NA)
        m = np.where(ny > 0, nx / np.maximum(ny, 1e-30), 0).reshape(NA, NA)
        ratios.append(m[m != 0])
        m = m + m.conj().T
        g = antenna_gains(m)
        ph = np.degrees(np.angle(g))[abs(g) > 0]
        fit = np.outer(g, g.conj())
        k = m != 0
        # corrcoef: all cells pooled, per baseline phase left in
        zz = both[..., p]
        c = np.vdot(vr[..., p][zz], v[..., p][zz]) / np.sqrt(
            np.vdot(vr[..., p][zz], vr[..., p][zz]).real
            * np.vdot(v[..., p][zz], v[..., p][zz]).real
        )
        a["pol"]["XY"[p]] = {
            "amp_percentiles_10_50_90": np.percentile(
                abs(g[abs(g) > 0]), [10, 50, 90]
            ).tolist(),
            "phase_deg": np.round(ph, 1).tolist(),
            "resultant_length": float(abs(np.exp(1j * np.radians(ph)).mean())),
            "rank1_explained": float(
                1 - (abs(m - fit)[k] ** 2).sum() / (abs(m[k]) ** 2).sum()
            ),
            "pooled_correlation": [float(c.real), float(c.imag)],
        }
    q = np.concatenate(ratios)
    a["loss_ratio"] = float(abs(q.sum()) / abs(q).sum())
    a["median_abs_ratio"] = float(np.median(abs(q)))
    res["arms"][arm] = a
    print(
        arm, {k: x for k, x in a.items() if k != "pol" and "chan" not in k}, flush=True
    )
    for k, x in a["pol"].items():
        print(" ", k, {i: j for i, j in x.items() if i != "phase_deg"}, flush=True)
out.write_text(json.dumps(res, indent=1) + "\n")
