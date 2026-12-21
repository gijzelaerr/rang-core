# SPDX-License-Identifier: MIT
"""A compact frequency-transformed beam: one base power pattern under a
per-channel scale and shift (issue #61, research/beam-model-61.md).

    P_f(x, y) = B(s_f x + a_f, s_f y + b_f)

`B` is a power pattern on a regular grid in degrees (bilinear, zero outside),
`s_f`, `a_f`, `b_f` are stored per fitted channel and interpolated linearly
in frequency (linear extrapolation from the nearest `EDGE_FIT` channels
beyond them). The form is that of Pashapour-Ahmadabadi et al. 2026
(arXiv:2611.26713, "GAMBIT"); the fit here is plain alternating least
squares, not their variational inference.

The fit reads a holography product as written by
`beam_holography.fetch_product` (`array_average_native.npy`, `small.npz`).
Models fitted to the de Villiers (2023) holography derive from CC BY-NC 4.0
data and are not shipped with snelkat.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy import ndimage, optimize, sparse
from scipy.sparse import linalg as sparse_linalg

C = 299792458.0
DISH_M = 13.5
EDGE_FIT = 32


# --------------------------------------------------------------------------
# Holography as Stokes I power


def stokes_i_maps(jones):
    """Stokes I power ½ Σ|J_ij|² of (4, ..., ny, nx) Jones maps (HH, HV, VH,
    VV first), normalised to 1 at the centre pixel (ny // 2, nx // 2)."""
    jones = np.asarray(jones)
    power = 0.5 * np.sum(np.abs(jones.astype(np.complex128)) ** 2, axis=0)
    ny, nx = power.shape[-2:]
    centre = power[..., ny // 2, nx // 2]
    return power / centre[..., None, None]


def load_average(product_dir):
    """(P, freq_hz, margin_deg): the array-average Stokes I cube
    (nchan, n, n) normalised at (0, 0), its channel frequencies and the grid."""
    product = Path(product_dir)
    small = np.load(product / "small.npz", allow_pickle=False)
    margin = np.asarray(small["margin_deg"], float)
    freq = np.asarray(small["freq_MHz"], float) * 1e6
    average = np.load(product / "array_average_native.npy", mmap_mode="r")
    out = np.empty(average.shape[1:], np.float64)
    for k in range(0, average.shape[1], 64):
        out[k : k + 64] = stokes_i_maps(average[:, k : k + 64])
    if margin[len(margin) // 2] != 0:
        raise ValueError("the grid's centre pixel is not at 0")
    return out, freq, margin


def radius_deg(margin):
    x, y = np.meshgrid(margin, margin)
    return np.hypot(x, y)


def channel_noise(power, margin, outer=0.8):
    """σ_k (research/beam-model-61.md): 1.4826 MAD over r > outer × the grid
    half-width of P_k − ½(P_{k−1} + P_{k+1}), times √(2/3); band ends use
    P_k − P_neighbour, times √½."""
    mask = radius_deg(margin) > outer * np.abs(margin).max()
    sigma = np.empty(len(power))
    for k in range(len(power)):
        if 0 < k < len(power) - 1:
            d = power[k] - 0.5 * (power[k - 1] + power[k + 1])
            factor = np.sqrt(2.0 / 3.0)
        else:
            d = power[k] - power[1 if k == 0 else k - 1]
            factor = np.sqrt(0.5)
        d = d[mask]
        sigma[k] = (
            1.4826 * np.median(np.abs(d - np.median(d))) * factor
            if np.all(np.isfinite(d))
            else np.inf
        )
    return sigma


def split_channels(usable, good, block=32, edge=16):
    """Fit, interior held-out, edge held-out and internal-validation channel
    indices (research/beam-model-61.md): `usable` are the usable channel
    indices in frequency order, `good` a boolean per usable channel."""
    usable = np.asarray(usable)
    good = np.asarray(good, bool)
    n = np.arange(len(usable))
    is_edge = (n < edge) | (n >= len(usable) - edge)
    b = n // block
    interior = (b % 4 == 2) & ~is_edge
    fit = ~is_edge & ~interior
    validation = fit & (b % 4 == 0)
    return {
        "fit": usable[fit & good],
        "interior": usable[interior & good],
        "edge": usable[is_edge & good],
        "validation": usable[validation & good],
        "dropped": usable[~good],
    }


# --------------------------------------------------------------------------
# The model


def _bilinear_rows(u, v, origin, step, m):
    """Sparse bilinear interpolation weights onto an m × m grid whose pixel
    (i, j) is at (origin + i step, origin + j step) along (v, u)."""
    fi = (v - origin) / step
    fj = (u - origin) / step
    i0 = np.floor(fi).astype(np.int64)
    j0 = np.floor(fj).astype(np.int64)
    ti = fi - i0
    tj = fj - j0
    rows, cols, vals = [], [], []
    r = np.arange(u.size)
    for di, wi in ((0, 1 - ti), (1, ti)):
        for dj, wj in ((0, 1 - tj), (1, tj)):
            ii, jj = i0 + di, j0 + dj
            ok = (ii >= 0) & (ii < m) & (jj >= 0) & (jj < m)
            rows.append(r[ok])
            cols.append(ii[ok] * m + jj[ok])
            vals.append((wi * wj)[ok])
    return np.concatenate(rows), np.concatenate(cols), np.concatenate(vals)


@dataclass
class ScaledBeam:
    """`base` (m, m) power on the grid `origin + step * arange(m)` (degrees,
    rows y, columns x); per-channel `scale`, `shift_x`, `shift_y` (degrees)
    at `freq_hz` (increasing)."""

    base: np.ndarray
    origin: float
    step: float
    freq_hz: np.ndarray
    scale: np.ndarray
    shift_x: np.ndarray
    shift_y: np.ndarray

    def params(self, freq_hz):
        """(s, a, b) at `freq_hz`: linear in frequency between stored
        channels, a least-squares line through the nearest EDGE_FIT stored
        channels beyond them."""
        f = np.atleast_1d(np.asarray(freq_hz, float))
        out = []
        for values in (self.scale, self.shift_x, self.shift_y):
            v = np.interp(f, self.freq_hz, values)
            for side, sel in (
                (f < self.freq_hz[0], slice(0, EDGE_FIT)),
                (f > self.freq_hz[-1], slice(-EDGE_FIT, None)),
            ):
                if np.any(side):
                    line = np.polyfit(self.freq_hz[sel], values[sel], 1)
                    v[side] = np.polyval(line, f[side])
            out.append(v)
        return tuple(out)

    def _sample(self, u, v):
        coords = np.stack(
            [(v - self.origin) / self.step, (u - self.origin) / self.step]
        )
        return ndimage.map_coordinates(
            self.base, coords, order=1, mode="constant", cval=0.0, prefilter=False
        )

    def power(self, x_deg, y_deg, freq_hz, normalise=True):
        """Stokes I power at one frequency, optionally divided by its value
        at (0, 0)."""
        x, y = np.broadcast_arrays(np.asarray(x_deg, float), np.asarray(y_deg, float))
        (s,), (a,), (b,) = self.params(freq_hz)
        out = self._sample((s * x + a).ravel(), (s * y + b).ravel()).reshape(x.shape)
        if normalise:
            out = out / self._sample(np.array([a]), np.array([b]))[0]
        return out

    def nbytes(self):
        """Stored size in float32 (base and the three parameter tracks with
        their frequencies)."""
        return 4 * (self.base.size + 4 * self.freq_hz.size) + 8

    def save(self, path):
        np.savez(
            path,
            base=self.base.astype(np.float32),
            origin=self.origin,
            step=self.step,
            freq_hz=self.freq_hz,
            scale=self.scale.astype(np.float32),
            shift_x=self.shift_x.astype(np.float32),
            shift_y=self.shift_y.astype(np.float32),
        )

    @classmethod
    def load(cls, path):
        d = np.load(path, allow_pickle=False)
        return cls(
            base=np.asarray(d["base"], np.float64),
            origin=float(d["origin"]),
            step=float(d["step"]),
            freq_hz=np.asarray(d["freq_hz"], float),
            scale=np.asarray(d["scale"], np.float64),
            shift_x=np.asarray(d["shift_x"], np.float64),
            shift_y=np.asarray(d["shift_y"], np.float64),
        )


def _laplacian(m):
    """Five-point Laplacian on an m × m grid (Neumann edges), sparse."""
    d = sparse.diags([np.ones(m - 1), -2 * np.ones(m), np.ones(m - 1)], [-1, 0, 1])
    d = d.tolil()
    d[0, 0] = d[-1, -1] = -1
    eye = sparse.identity(m)
    return (sparse.kron(eye, d) + sparse.kron(d, eye)).tocsr()


def _solve_base(power, margin, scale, sx, sy, origin, step, m, lam):
    """Least-squares base given the transforms: min Σ_k |A_k B − P_k|² +
    lam K |L B|², through the normal equations (sparse direct)."""
    x, y = np.meshgrid(margin, margin)
    x, y = x.ravel(), y.ravel()
    normal = sparse.csr_matrix((m * m, m * m))
    rhs = np.zeros(m * m)
    for k in range(len(power)):
        r, c, w = _bilinear_rows(
            scale[k] * x + sx[k], scale[k] * y + sy[k], origin, step, m
        )
        a = sparse.csr_matrix((w, (r, c)), shape=(x.size, m * m))
        normal = normal + (a.T @ a)
        rhs += a.T @ power[k].ravel()
    lap = _laplacian(m)
    normal = (
        normal
        + lam * len(power) * (lap.T @ lap)
        + 1e-9 * len(power) * sparse.identity(m * m)
    )
    return sparse_linalg.spsolve(normal.tocsc(), rhs).reshape(m, m)


def _fit_params(model, power_k, margin, start):
    x, y = np.meshgrid(margin, margin)
    x, y = x.ravel(), y.ravel()
    target = power_k.ravel()

    def residual(p):
        return model._sample(p[0] * x + p[1], p[0] * y + p[2]) - target

    return optimize.least_squares(residual, start, x_scale=(1e-2, 1e-3, 1e-3)).x


def fit_scaled_beam(
    power, freq_hz, margin, factor=2, lam=1e-3, rounds=6, ref=None, log=None
):
    """Fit a ScaledBeam to `power` (K, n, n) at `freq_hz` (K, increasing) on
    the grid `margin` (degrees). The reference channel `ref` (default the
    highest) keeps s = 1, a = b = 0, which fixes the gauge; the base grid
    covers the data grid with `factor` × its sampling."""
    power = np.asarray(power, float)
    freq_hz = np.asarray(freq_hz, float)
    order = np.argsort(freq_hz)
    power, freq_hz = power[order], freq_hz[order]
    ref = len(freq_hz) - 1 if ref is None else ref
    pixel = float(margin[1] - margin[0])
    step = pixel / factor
    origin = float(margin[0])
    m = round(float(margin[-1] - margin[0]) / step) + 1
    scale = freq_hz / freq_hz[ref]
    sx = np.zeros(len(freq_hz))
    sy = np.zeros(len(freq_hz))
    model = None
    for round_ in range(rounds):
        base = _solve_base(power, margin, scale, sx, sy, origin, step, m, lam)
        model = ScaledBeam(
            base, origin, step, freq_hz, scale.copy(), sx.copy(), sy.copy()
        )
        for k in range(len(freq_hz)):
            if k == ref:
                continue
            scale[k], sx[k], sy[k] = _fit_params(
                model, power[k], margin, (scale[k], sx[k], sy[k])
            )
        if log is not None:
            log(f"round {round_}: s {scale.min():.4f}-{scale.max():.4f}")
    base = _solve_base(power, margin, scale, sx, sy, origin, step, m, lam)
    return ScaledBeam(base, origin, step, freq_hz, scale, sx, sy)


# --------------------------------------------------------------------------
# Baselines and scores


def gaussian_power(x_deg, y_deg, freq_hz):
    """The pipeline's beam (`src/lib.rs` `voltage`): power FWHM 1.02 λ / 13.5 m."""
    fwhm = np.degrees(1.02 * C / freq_hz / DISH_M)
    r2 = np.asarray(x_deg) ** 2 + np.asarray(y_deg) ** 2
    return np.exp(-4.0 * np.log(2.0) * r2 / fwhm**2)


def jimbeam_power(model, x_deg, y_deg, freq_hz):
    """katbeam JimBeam Stokes I ½(|HH|² + |VV|²), normalised at (0, 0)."""
    mhz = freq_hz / 1e6
    hh = model.HH(x_deg, y_deg, mhz)
    vv = model.VV(x_deg, y_deg, mhz)
    p = 0.5 * (np.abs(hh) ** 2 + np.abs(vv) ** 2)
    z = np.zeros(1)
    c = 0.5 * (np.abs(model.HH(z, z, mhz)) ** 2 + np.abs(model.VV(z, z, mhz)) ** 2)
    return p / c[0]


def gambit_power(base, scale, shift_l, shift_m, orientation=0):
    """GAMBIT's documented transform on its native grid, reimplemented:
    base sampled at ((i − c) s + Δm + c, (j − c) s + Δl + c), c = (n − 1)/2,
    bilinear, zero outside; then one of 8 orientations (0: as is; bit 0
    transpose, bit 1 flip rows, bit 2 flip columns)."""
    n = base.shape[0]
    c = (n - 1) / 2.0
    i, j = np.indices(base.shape, dtype=float)
    coords = np.stack([(i - c) * scale + shift_m + c, (j - c) * scale + shift_l + c])
    out = ndimage.map_coordinates(base, coords, order=1, mode="constant", cval=0.0)
    if orientation & 1:
        out = out.T
    if orientation & 2:
        out = out[::-1, :]
    if orientation & 4:
        out = out[:, ::-1]
    return out


def regions(margin, freq_hz):
    """Boolean masks (main lobe, inner, full) at one frequency."""
    r = radius_deg(margin)
    theta = np.degrees(C / freq_hz / DISH_M)
    return {
        "main": r <= 0.75 * theta,
        "inner": r <= 2.5 * theta,
        "full": np.ones_like(r, bool),
    }


def score_map(model_map, data_map, margin, freq_hz, sigma):
    """MSD per region, the main-lobe 99th-percentile |Δ| and χ²/dof at 5σ."""
    d = np.asarray(model_map, float) - np.asarray(data_map, float)
    out = {}
    for name, mask in regions(margin, freq_hz).items():
        out[f"msd_{name}"] = float(np.mean(d[mask] ** 2))
    main = regions(margin, freq_hz)["main"]
    out["e99_main"] = float(np.percentile(np.abs(d[main]), 99))
    out["chi2_5sigma"] = float(np.mean(d**2) / (5 * sigma) ** 2)
    return out


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()
