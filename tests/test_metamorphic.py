# SPDX-License-Identifier: MIT
"""Metamorphic tests of the physics (issue #423).

Exact identities that hold without an oracle, on small seeded inputs:

1. adjointness of degridding and gridding, `<A x, y> = <x, A^H y>`, for the
   exact gridder (`core_wgridder`, 2D and w-stacked, f64 and f32) and the
   w-stacking gridder (`core_grid.invert`, which has no degridder: checked
   against a direct Fourier sum at its kernel accuracy);
2. RIME gauge: a phase `exp(i phi_a)` on every gain of antenna `a` turns the
   corrected baseline `pq` into `exp(-i (phi_p - phi_q))` times itself, so a
   common phase leaves the corrected data unchanged (`cal_apply.apply_jones`);
3. feed-angle equivariance: P with the same angle `a` on both feeds turns
   Stokes `(Q, U)` by `2a` (`cal_pol.rotate`), and its inverse undoes it;
4. Fourier shift: moving the sky by `(dl, dm)` multiplies coplanar
   visibilities by `exp(+-2 pi i (u dl + v dm))` (`core.predict_components`,
   positive phase; `core_wgridder.dirty2vis` with `center_x/y`, negative);
5. conjugation and baseline swap: `V(-uvw) = conj V(uvw)` for a real sky, and
   `correct(V_pq^H on qp) = correct(V_pq on pq)^H`;
6. a Hermitian PSF: point symmetric for coplanar uvw, and `PSF(-uvw) =
   PSF(uvw)` with w.

Every identity is a `_check_*` function that calls the library through its
module attribute and returns `(residual, tolerance)`; the tolerance is
derived in the function (float64 or float32 roundoff, or the gridder's
accuracy where the operator is approximate). The `mutation` tests swap the
library call for a seeded defect with `monkeypatch` (a sign flip, a missing
conjugate, a transposed antenna index, a wrong shift sign, ...) and require
the same check to fail by at least `MARGIN` times its tolerance, so each
test is shown to bite. The whole file takes well under 5 s.
"""

import numpy as np
import pytest
from snel import cal_apply, cal_pol, core, core_grid, core_wgridder

C_LIGHT = 299792458.0
EPS64 = float(np.finfo(np.float64).eps)
EPS32 = float(np.finfo(np.float32).eps)
# A mutant must miss its identity by this many tolerances.
MARGIN = 100.0
# The exact gridder's requested accuracy in the checks that go through it.
GRID_EPS = 1e-10
# `core_wgridder.vis2dirty`/`dirty2vis` reach `epsilon` as an L2-relative
# error of each result; an identity between two such results (both
# approximate) can differ by twice that, and a pointwise comparison by a
# few times more: the budget is 10 epsilon.
GRID_BUDGET = 10.0
# core_grid.invert with padding 2 and a 15-tap kernel agrees with the exact
# gridder to 1e-3 of the PSF peak per pixel
# (tests/test_core_wgridder.py::test_fits_image_matches_wstacking_orientation).
WSTACK_ACCURACY = 1e-3

pytestmark = pytest.mark.metamorphic


def _holds(check, *args, **kw):
    resid, tol = check(*args, **kw)
    assert resid <= tol, f"residual {resid:.3g} above tolerance {tol:.3g}"


def _bites(check, *args, **kw):
    resid, tol = check(*args, **kw)
    assert resid > MARGIN * tol, (
        f"mutant residual {resid:.3g} not above {MARGIN:g} x tolerance {tol:.3g}"
    )


def _uvw(rng, nrow, dx, freq, wmax):
    """Baselines (m) filling the uv plane up to 0.45 / dx at the top
    frequency, with |w| up to `wmax` wavelengths."""
    lam = freq.max() / C_LIGHT
    return np.stack(
        [
            rng.uniform(-0.45, 0.45, nrow) / dx / lam,
            rng.uniform(-0.45, 0.45, nrow) / dx / lam,
            rng.uniform(-wmax, wmax, nrow) / lam,
        ],
        axis=1,
    )


def _cplx(rng, shape):
    return rng.standard_normal(shape) + 1j * rng.standard_normal(shape)


# -- 1. adjointness ------------------------------------------------------------

FREQ = np.array([1.0e9, 1.2e9, 1.4e9])


def _wgrid_case(seed=423, n=32, nrow=50, wmax=400.0):
    rng = np.random.default_rng(seed)
    dx = 0.2 / n
    uvw = _uvw(rng, nrow, dx, FREQ, wmax)
    wgt = rng.uniform(0.5, 1.5, (nrow, len(FREQ)))
    return rng, uvw, wgt, dx


def _check_wgrid_adjoint(single=False, do_wgridding=True, **kw):
    """`Re <dirty2vis x, y> = <x, vis2dirty y>` with the same uvw and weights
    (one plan for both). Tolerance: the two directions use the same kernel
    values, FFT and phases, so the identity is exact in exact arithmetic;
    each output value carries at most a kernel sum of `supp^ndim` terms and
    an FFT of depth `log2(nu nv)`, each adding an epsilon relative to the
    Cauchy-Schwarz scale `|A x| |y|`. The budget is 8 eps (supp^ndim +
    log2(nu nv)), ndim 3 with w-planes, 2 without."""
    rng, uvw, wgt, dx = _wgrid_case()
    n = 32
    real, cplx = (np.float32, np.complex64) if single else (np.float64, np.complex128)
    x = rng.standard_normal((n, n)).astype(real)
    y = _cplx(rng, wgt.shape).astype(cplx)
    common = {
        "uvw": uvw,
        "freq": FREQ,
        "wgt": wgt.astype(real),
        "pixsize_x": dx,
        "pixsize_y": dx,
        "epsilon": 1e-5 if single else 1e-12,
        "do_wgridding": do_wgridding,
        **kw,
    }
    ax, info = core_wgridder.dirty2vis(dirty=x, return_info=True, **common)
    aty = core_wgridder.vis2dirty(vis=y, npix_x=n, npix_y=n, **common)
    ax = ax.astype(np.complex128)
    lhs = np.real(np.vdot(ax, y.astype(np.complex128)))
    rhs = float(np.sum(x.astype(np.float64) * aty.astype(np.float64)))
    resid = abs(lhs - rhs) / (np.linalg.norm(ax) * np.linalg.norm(y))
    ndim = 3 if do_wgridding and info["nplanes"] > 1 else 2
    eps = EPS32 if single else EPS64
    tol = 8 * eps * (info["supp"] ** ndim + np.log2(info["nu"] * info["nv"]))
    return resid, tol


WGRID_CASES = {
    "f64-wplanes": {"do_wgridding": True},
    "f64-2d": {"do_wgridding": False},
    "f64-flipped-shifted": {
        "do_wgridding": True,
        "flip_u": True,
        "flip_v": True,
        "flip_w": True,
        "center_x": 0.013,
        "center_y": -0.007,
    },
    "f32-wplanes": {"single": True, "do_wgridding": True},
}


@pytest.mark.parametrize("case", WGRID_CASES)
def test_wgridder_adjoint(case):
    _holds(_check_wgrid_adjoint, **WGRID_CASES[case])


def _with(module, name, monkeypatch, wrap):
    real = getattr(module, name)
    monkeypatch.setattr(module, name, wrap(real))


def _mut_dirty2vis_conj(real):
    def mutant(**kw):
        out = real(**kw)
        if kw.get("return_info"):
            return np.conj(out[0]), out[1]
        return np.conj(out)

    return mutant


def _mut_dirty2vis_transposed(real):
    def mutant(**kw):
        return real(**{**kw, "dirty": np.ascontiguousarray(kw["dirty"].T)})

    return mutant


def _mut_vis2dirty_v_sign(real):
    def mutant(**kw):
        uvw = np.array(kw["uvw"], np.float64)
        uvw[:, 1] *= -1
        return real(**{**kw, "uvw": uvw})

    return mutant


WGRID_MUTANTS = {
    "missing-conjugate": ("dirty2vis", _mut_dirty2vis_conj),
    "transposed-image": ("dirty2vis", _mut_dirty2vis_transposed),
    "v-sign-flip": ("vis2dirty", _mut_vis2dirty_v_sign),
}


@pytest.mark.mutation
@pytest.mark.parametrize("mutant", WGRID_MUTANTS)
def test_wgridder_adjoint_mutants(mutant, monkeypatch):
    name, wrap = WGRID_MUTANTS[mutant]
    _with(core_wgridder, name, monkeypatch, wrap)
    _bites(_check_wgrid_adjoint, **WGRID_CASES["f64-wplanes"])


WSTACK = {"width": 48, "scale": 60.0, "nrow": 60, "freq": np.array([1.2e9, 1.4e9])}


def _wstack_case(seed=4231):
    rng = np.random.default_rng(seed)
    n, freq = WSTACK["width"], WSTACK["freq"]
    cell = WSTACK["scale"] * np.pi / 648000.0
    uvw = _uvw(rng, WSTACK["nrow"], cell, freq, 100.0)
    return rng, uvw, n, freq, cell


def _fits_dft(uvw, freq, n, cell, pixels, values):
    """Visibilities of point pixels `(row j, column i)` of a FITS-order image
    (core_wgridder.fits_image's orientation: the snelkat image with v and w
    flipped, transposed): `sum x exp(-2 pi i (u l - v m - w (n - 1)))`."""
    u, v, w = (uvw[:, k, None] * freq / C_LIGHT for k in range(3))
    vis = np.zeros(u.shape, np.complex128)
    for (j, i), x in zip(pixels, values, strict=True):
        l, m = (i - n // 2) * cell, (j - n // 2) * cell
        n1 = np.sqrt(1 - l * l - m * m) - 1
        vis += x * np.exp(-2j * np.pi * (u * l - v * m - w * n1))
    return vis


def _check_wstack_adjoint():
    """The w-stacking gridder has no degridder: its image `invert(y)`
    (normalised by the PSF centre, `S = sum W`) is checked as the adjoint
    of a direct Fourier sum `A` over a few point pixels in the inner half,
    `Re <A x, W y> = S <x, invert(y)>`, with `y = A x` plus noise so that
    both sides are of order `S |x|^2`. Tolerance: each pixel of `invert(y)`
    is within `WSTACK_ACCURACY` of the exact image per unit visibility
    modulus, so the residual divided by `S |x|_1 max|y|` is below it."""
    rng, uvw, n, freq, cell = _wstack_case()
    pixels = [tuple(p) for p in rng.integers(n // 4, 3 * n // 4, (6, 2))]
    pixels = list(dict.fromkeys(pixels))
    x = rng.uniform(0.5, 1.5, len(pixels))
    y = _fits_dft(uvw, freq, n, cell, pixels, x) + 0.3 * _cplx(rng, (len(uvw), 2))
    y = y.astype(np.complex64)
    wgt = rng.uniform(0.5, 1.5, y.shape).astype(np.float32)
    out = core_grid.invert(
        uvw,
        freq,
        y,
        wgt,
        np.ones_like(wgt),
        n,
        n,
        WSTACK["scale"],
        w_layers=32,
        kernel_size=15,
        padding=2.0,
    )
    s = float(wgt.sum(dtype=np.float64))
    ax = _fits_dft(uvw, freq, n, cell, pixels, x)
    lhs = float(np.real(np.vdot(ax, wgt * y.astype(np.complex128))))
    rhs = s * float(sum(v * out["dirty"][j, i] for (j, i), v in zip(pixels, x)))
    resid = abs(lhs - rhs) / (s * np.abs(x).sum() * np.abs(y).max())
    return resid, WSTACK_ACCURACY


def test_wstack_adjoint():
    _holds(_check_wstack_adjoint)


def _mut_invert_conj(real):
    return lambda uvw, f, data, *a, **kw: real(uvw, f, np.conj(data), *a, **kw)


def _mut_invert_v_sign(real):
    def mutant(uvw, *a, **kw):
        uvw = np.array(uvw, np.float64)
        uvw[:, 1] *= -1
        return real(uvw, *a, **kw)

    return mutant


WSTACK_MUTANTS = {
    "missing-conjugate": _mut_invert_conj,
    "v-sign-flip": _mut_invert_v_sign,
}


@pytest.mark.mutation
@pytest.mark.parametrize("mutant", WSTACK_MUTANTS)
def test_wstack_adjoint_mutants(mutant, monkeypatch):
    _with(core_grid, "invert", monkeypatch, WSTACK_MUTANTS[mutant])
    _bites(_check_wstack_adjoint)


# -- 2. RIME gauge -------------------------------------------------------------

NANT = 7


def _jones_case(seed=4232, nchan=3):
    rng = np.random.default_rng(seed)
    a1, a2 = (np.array(v) for v in zip(*[
        (p, q) for p in range(NANT) for q in range(p + 1, NANT)
    ]))  # fmt: skip
    data = _cplx(rng, (len(a1), nchan, 4)).astype(np.complex64)
    gains = np.eye(2) + 0.3 * _cplx(rng, (1, 1, NANT, 2, 2))
    return rng, data, a1, a2, gains


def _correct(data, a1, a2, gains):
    out, flag = cal_apply.apply_jones(
        data,
        False,
        a1,
        a2,
        gains,
        True,
        np.zeros(len(a1), np.uint32),
        np.zeros(data.shape[1], np.uint32),
    )
    assert not flag.any()
    return out.astype(np.complex128)


def _f32_budget(*cells):
    """Per cell `8 eps32 max|cell|`: the kernel works in float64 and rounds
    each value to complex64 once (relative error eps32 / 2 per component),
    and the identity compares two such results, one of them multiplied by
    a unit phase in float64; 8 eps32 of the cell's largest correlation
    covers both roundings with a factor 2 to spare."""
    scale = np.max([np.abs(c).max(axis=-1, keepdims=True) for c in cells], axis=0)
    return 8 * EPS32 * scale


def _check_gauge(common=False):
    """`correct` with gains `exp(i phi_a) G_a` equals `exp(-i (phi_p -
    phi_q))` times `correct` with `G_a`; a common phase leaves it
    unchanged."""
    rng, data, a1, a2, gains = _jones_case()
    phi = rng.uniform(-np.pi, np.pi, NANT)
    if common:
        phi[:] = phi[0]
    base = _correct(data, a1, a2, gains)
    turned = _correct(data, a1, a2, gains * np.exp(1j * phi)[None, None, :, None, None])
    want = base * np.exp(-1j * (phi[a1] - phi[a2]))[:, None, None]
    budget = _f32_budget(base, turned)
    return float(np.max(np.abs(turned - want) / budget)), 1.0


@pytest.mark.parametrize("common", [True, False], ids=["common", "per-antenna"])
def test_rime_gauge(common):
    _holds(_check_gauge, common=common)


def _mut_jones_q_unconjugated(real):
    """`G_p^-1 V G_q^-T` instead of `G_q^-H`: the kernel is given the gains
    twice, the second copy conjugated, and the q side reads the copy
    (`(conj G)^-H = G^-T`)."""

    def mutant(data, flag, a1, a2, gains, valid, tb, fb, **kw):
        nant = gains.shape[2]
        twice = np.concatenate([gains, np.conj(gains)], axis=2)
        return real(data, flag, a1, np.asarray(a2) + nant, twice, valid, tb, fb, **kw)

    return mutant


def _mut_jones_swapped_antennas(real):
    def mutant(data, flag, a1, a2, *a, **kw):
        return real(data, flag, a2, a1, *a, **kw)

    return mutant


@pytest.mark.mutation
@pytest.mark.parametrize(
    "mutant, common",
    [
        ("missing-conjugate", True),
        ("missing-conjugate", False),
        ("transposed-antenna-index", False),
    ],
)
def test_rime_gauge_mutants(mutant, common, monkeypatch):
    wrap = {
        "missing-conjugate": _mut_jones_q_unconjugated,
        "transposed-antenna-index": _mut_jones_swapped_antennas,
    }[mutant]
    _with(cal_apply, "apply_jones", monkeypatch, wrap)
    _bites(_check_gauge, common=common)


# -- 3. feed angle -------------------------------------------------------------


def _stokes_to_linear(i, q, u, v):
    return np.stack([i + q, u + 1j * v, u - 1j * v, i - q], axis=-1)


def _linear_to_stokes(c):
    xx, xy, yx, yy = (c[..., k] for k in range(4))
    return (xx + yy) / 2, (xx - yy) / 2, (xy + yx) / 2, (xy - yx) / 2j


def _feed_case(seed=4233, nrow=40, nchan=3):
    rng = np.random.default_rng(seed)
    data = _cplx(rng, (nrow, nchan, 4)).astype(np.complex64)
    angle = rng.uniform(-np.pi, np.pi, nrow)
    # CARACal's feed_angle_rotation of -90 deg, and no rotation.
    angle[:2] = (-np.pi / 2, 0.0)
    return rng, data, angle


def _check_feed_stokes():
    """P = [[c, s], [-s, c]] on both feeds (`V = P M P^T`) with one angle
    `a` rotates the linear-feed coherencies of Stokes (I, Q, U, V) to those
    of (I, Q cos 2a + U sin 2a, -Q sin 2a + U cos 2a, V)
    (core/src/cal/parang.rs); -90 deg turns (Q, U) into (-Q, -U)."""
    _, data, a = _feed_case()
    i, q, u, v = _linear_to_stokes(data.astype(np.complex128))
    c2, s2 = (f(2 * a)[:, None] for f in (np.cos, np.sin))
    want = _stokes_to_linear(i, q * c2 + u * s2, -q * s2 + u * c2, v)
    got = cal_pol.rotate(data, a, a).astype(np.complex128)
    return float(np.max(np.abs(got - want) / _f32_budget(got, want))), 1.0


def _check_feed_round_trip():
    """Different angles on the two feeds: the inverse undoes P, and two
    rotations compose by adding angles. Tolerance: two complex64 roundings
    per side (`_f32_budget`, doubled)."""
    rng, data, ap = _feed_case()
    aq = rng.uniform(-np.pi, np.pi, len(ap))
    bp, bq = (rng.uniform(-np.pi, np.pi, len(ap)) for _ in range(2))
    ref = data.astype(np.complex128)
    once = cal_pol.rotate(data, ap, aq)
    back = cal_pol.rotate(once, ap, aq, inverse=True).astype(np.complex128)
    twice = cal_pol.rotate(once, bp, bq).astype(np.complex128)
    joint = cal_pol.rotate(data, ap + bp, aq + bq).astype(np.complex128)
    r1 = np.max(np.abs(back - ref) / (2 * _f32_budget(back, ref)))
    r2 = np.max(np.abs(twice - joint) / (2 * _f32_budget(twice, joint)))
    return float(max(r1, r2)), 1.0


def test_feed_angle_rotates_stokes():
    _holds(_check_feed_stokes)


def test_feed_angle_round_trip_and_composition():
    _holds(_check_feed_round_trip)


def _mut_rotate_sign(real):
    """P^T for P: the angle's sign flipped."""
    return lambda data, ap, aq, inverse=False: real(
        data, -np.asarray(ap), -np.asarray(aq), inverse
    )


def _mut_rotate_inverse_swapped(real):
    """The inverse reads antenna 2's angle for antenna 1 and back."""
    return lambda data, ap, aq, inverse=False: real(
        data, *((aq, ap) if inverse else (ap, aq)), inverse
    )


@pytest.mark.mutation
@pytest.mark.parametrize(
    "mutant, check",
    [
        ("sign-flip", _check_feed_stokes),
        ("transposed-antenna-index", _check_feed_round_trip),
    ],
)
def test_feed_angle_mutants(mutant, check, monkeypatch):
    wrap = {
        "sign-flip": _mut_rotate_sign,
        "transposed-antenna-index": _mut_rotate_inverse_swapped,
    }[mutant]
    _with(cal_pol, "rotate", monkeypatch, wrap)
    _bites(check)


# -- 4. Fourier shift ----------------------------------------------------------

ARCMIN = np.pi / 10800


def _sky(rng, nsrc=4):
    """Three points and a Gaussian within 20 arcmin, flat spectra."""
    return {
        "lm": rng.uniform(-20, 20, (nsrc, 2)) * ARCMIN,
        "kind": np.array([0] * (nsrc - 1) + [1]),
        "flux": rng.uniform(0.5, 2.0, nsrc),
        "coeffs": np.zeros((nsrc, 1)),
        "log_poly": np.zeros(nsrc, bool),
        "ref_freq": np.full(nsrc, 1.3e9),
        "gauss_shape": np.array([[0, 0, 0]] * (nsrc - 1) + [[3 * ARCMIN, ARCMIN, 0.4]]),
    }


def _predict_case(seed=4234, nrow=60, coplanar=True):
    rng = np.random.default_rng(seed)
    uvw = rng.uniform(-4000.0, 4000.0, (nrow, 3))
    if coplanar:
        uvw[:, 2] = 0.0
    return rng, uvw, _sky(rng)


def _phase_budget(uvw, sky):
    """Float64 roundoff of a DFT: each term's phase `2 pi (u l + v m + w
    (n - 1)) nu / c` of size `Phi` carries an error of a few eps Phi, sin
    and cos a few eps; summed over sources and doubled for the two sides,
    `16 eps (1 + Phi_max) sum|S|`."""
    lam = FREQ.max() / C_LIGHT
    phi = 2 * np.pi * lam * np.abs(uvw).sum(axis=1).max() * np.abs(sky["lm"]).max()
    return 16 * EPS64 * (1 + phi) * np.abs(sky["flux"]).sum()


def _check_predict_shift():
    """Moving every component by (dl, dm) multiplies coplanar visibilities
    by `exp(+2 pi i (u dl + v dm) nu / c)` (positive Fourier phase,
    core/src/predict.rs)."""
    _rng, uvw, sky = _predict_case()
    d = np.array([3.7, -2.1]) * ARCMIN
    base = core.predict_components(uvw, FREQ, **sky)
    moved = core.predict_components(uvw, FREQ, **{**sky, "lm": sky["lm"] + d})
    ph = 2 * np.pi * (uvw[:, :1] * d[0] + uvw[:, 1:2] * d[1]) * FREQ / C_LIGHT
    want = base * np.exp(1j * ph)
    shifted = {**sky, "lm": sky["lm"] + d}
    return float(np.abs(moved - want).max()), _phase_budget(uvw, shifted)


def _check_wgrid_shift():
    """`center_x/y` puts the image centre at (cx, cy): for coplanar uvw the
    degridded visibilities are those of the unshifted image times
    `exp(-2 pi i (u cx + v cy) nu / c)`. Tolerance: both are approximations
    at `GRID_EPS` (L2-relative), `GRID_BUDGET` of it."""
    rng, uvw, _wgt, dx = _wgrid_case(seed=4235, wmax=0.0)
    x = rng.standard_normal((32, 32))
    common = {"uvw": uvw, "freq": FREQ, "pixsize_x": dx, "pixsize_y": dx}
    common |= {"epsilon": GRID_EPS, "do_wgridding": False}
    cx, cy = 3.3 * dx, -5.6 * dx
    base = core_wgridder.dirty2vis(dirty=x, **common)
    moved = core_wgridder.dirty2vis(dirty=x, center_x=cx, center_y=cy, **common)
    ph = 2 * np.pi * (uvw[:, :1] * cx + uvw[:, 1:2] * cy) * FREQ / C_LIGHT
    want = base * np.exp(-1j * ph)
    resid = np.linalg.norm(moved - want) / np.linalg.norm(want)
    return float(resid), GRID_BUDGET * GRID_EPS


def test_predict_shift():
    _holds(_check_predict_shift)


def test_wgridder_shift():
    _holds(_check_wgrid_shift)


def _mut_predict_lm_sign(real):
    """Phase sign flipped (equivalently the sky mirrored through the
    phase centre)."""
    return lambda uvw, f, lm, *a, **kw: real(uvw, f, -np.asarray(lm), *a, **kw)


def _mut_dirty2vis_center_sign(real):
    def mutant(**kw):
        for key in ("center_x", "center_y"):
            if key in kw:
                kw[key] = -kw[key]
        return real(**kw)

    return mutant


@pytest.mark.mutation
@pytest.mark.parametrize(
    "module, name, wrap, check",
    [
        (core, "predict_components", _mut_predict_lm_sign, _check_predict_shift),
        (core_wgridder, "dirty2vis", _mut_dirty2vis_center_sign, _check_wgrid_shift),
    ],
    ids=["predict-wrong-shift-sign", "wgridder-wrong-shift-sign"],
)
def test_shift_mutants(module, name, wrap, check, monkeypatch):
    _with(module, name, monkeypatch, wrap)
    _bites(check)


# -- 5. conjugation and baseline swap -------------------------------------------


def _check_predict_conjugation():
    """A real sky: `V(-uvw) = conj V(uvw)`, with w and a Gaussian."""
    _rng, uvw, sky = _predict_case(coplanar=False)
    fwd = core.predict_components(uvw, FREQ, **sky)
    rev = core.predict_components(-uvw, FREQ, **sky)
    return float(np.abs(rev - np.conj(fwd)).max()), _phase_budget(uvw, sky)


def _check_wgrid_conjugation():
    """A real image: `dirty2vis(-uvw) = conj dirty2vis(uvw)`, and
    `vis2dirty(-uvw, conj y) = vis2dirty(uvw, y)`, with w-planes.
    Tolerance: `GRID_BUDGET` x `GRID_EPS`, L2-relative."""
    rng, uvw, wgt, dx = _wgrid_case(seed=4236)
    x = rng.standard_normal((32, 32))
    y = _cplx(rng, wgt.shape)
    common = {"freq": FREQ, "wgt": wgt, "pixsize_x": dx, "pixsize_y": dx}
    common["epsilon"] = GRID_EPS
    fwd = core_wgridder.dirty2vis(uvw=uvw, dirty=x, **common)
    rev = core_wgridder.dirty2vis(uvw=-uvw, dirty=x, **common)
    r1 = np.linalg.norm(rev - np.conj(fwd)) / np.linalg.norm(fwd)
    img = core_wgridder.vis2dirty(uvw=uvw, vis=y, npix_x=32, npix_y=32, **common)
    neg = core_wgridder.vis2dirty(
        uvw=-uvw, vis=np.conj(y), npix_x=32, npix_y=32, **common
    )
    r2 = np.linalg.norm(neg - img) / np.linalg.norm(img)
    return float(max(r1, r2)), GRID_BUDGET * GRID_EPS


def _hermitian(c):
    """The 2x2 Hermitian transpose of XX XY YX YY."""
    return np.conj(c[..., [0, 2, 1, 3]])


def _check_jones_swap():
    """`V_qp = V_pq^H`: correcting `V_pq^H` on baseline qp gives the
    Hermitian transpose of correcting `V_pq` on pq (`G_q^-1 V^H G_p^-H =
    (G_p^-1 V G_q^-H)^H`)."""
    _, data, a1, a2, gains = _jones_case(seed=4237)
    pq = _correct(data, a1, a2, gains)
    qp = _correct(_hermitian(data), a2, a1, gains)
    want = _hermitian(pq)
    return float(np.max(np.abs(qp - want) / _f32_budget(qp, want))), 1.0


def test_predict_conjugation():
    _holds(_check_predict_conjugation)


def test_wgridder_conjugation():
    _holds(_check_wgrid_conjugation)


def test_rime_baseline_swap():
    _holds(_check_jones_swap)


def _fold(uvw):
    """Rows with u < 0, which a Hermitian fold maps to -uvw."""
    return np.asarray(uvw)[:, 0] < 0


def _mut_predict_fold(real):
    """The u < 0 half plane folded onto u > 0 without the conjugate."""

    def mutant(uvw, f, *a, **kw):
        neg = _fold(uvw)
        folded = np.where(neg[:, None], -np.asarray(uvw), uvw)
        return real(folded, f, *a, **kw)

    return mutant


def _mut_dirty2vis_fold(real):
    def mutant(**kw):
        neg = _fold(kw["uvw"])
        return real(**{**kw, "uvw": np.where(neg[:, None], -kw["uvw"], kw["uvw"])})

    return mutant


@pytest.mark.mutation
@pytest.mark.parametrize(
    "module, name, wrap, check",
    [
        (core, "predict_components", _mut_predict_fold, _check_predict_conjugation),
        (core_wgridder, "dirty2vis", _mut_dirty2vis_fold, _check_wgrid_conjugation),
        (
            cal_apply,
            "apply_jones",
            _mut_jones_q_unconjugated,
            _check_jones_swap,
        ),
    ],
    ids=[
        "predict-fold-missing-conjugate",
        "wgridder-fold-missing-conjugate",
        "jones-missing-conjugate",
    ],
)
def test_conjugation_mutants(module, name, wrap, check, monkeypatch):
    _with(module, name, monkeypatch, wrap)
    _bites(check)


# -- 6. Hermitian PSF ----------------------------------------------------------


def _psf(uvw, wgt, dx, n=32, **kw):
    return core_wgridder.vis2dirty(
        uvw=uvw,
        freq=FREQ,
        vis=np.ones(wgt.shape, np.complex128),
        wgt=wgt,
        npix_x=n,
        npix_y=n,
        pixsize_x=dx,
        pixsize_y=dx,
        epsilon=GRID_EPS,
        **kw,
    )


def _check_psf_point_symmetric():
    """Coplanar uvw: the PSF is real and even, `PSF(l, m) = PSF(-l, -m)`
    about pixel (n/2, n/2) (row and column 0 have no partner). Tolerance:
    `GRID_BUDGET` x `GRID_EPS` of the peak `sum W`."""
    _rng, uvw, wgt, dx = _wgrid_case(seed=4238, wmax=0.0)
    psf = _psf(uvw, wgt, dx, do_wgridding=False)
    inner = psf[1:, 1:]
    resid = np.abs(inner - inner[::-1, ::-1]).max() / wgt.sum()
    return float(resid), GRID_BUDGET * GRID_EPS


def _check_psf_w():
    """With w the PSF is not point symmetric (n - 1 is even in l, m), but
    `PSF(-uvw) = PSF(uvw)`: `Re exp(-i t) = Re exp(i t)`."""
    _rng, uvw, wgt, dx = _wgrid_case(seed=4239)
    a = _psf(uvw, wgt, dx)
    b = _psf(-uvw, wgt, dx)
    return float(np.abs(a - b).max() / wgt.sum()), GRID_BUDGET * GRID_EPS


def _check_wstack_psf():
    """The w-stacking gridder's PSF for coplanar uvw is point symmetric
    about (n/2, n/2) to `WSTACK_ACCURACY` of its unit peak."""
    rng, uvw, n, freq, _cell = _wstack_case(seed=4240)
    uvw[:, 2] = 0.0
    wgt = rng.uniform(0.5, 1.5, (len(uvw), len(freq))).astype(np.float32)
    out = core_grid.invert(
        uvw,
        freq,
        np.ones(wgt.shape, np.complex64),
        wgt,
        np.ones_like(wgt),
        n,
        n,
        WSTACK["scale"],
        w_layers=1,
        kernel_size=15,
        padding=2.0,
    )
    inner = out["psf"][1:, 1:]
    return float(np.abs(inner - inner[::-1, ::-1]).max()), WSTACK_ACCURACY


def test_psf_point_symmetric():
    _holds(_check_psf_point_symmetric)


def test_psf_with_w_is_even_in_uvw():
    _holds(_check_psf_w)


def test_wstack_psf_point_symmetric():
    _holds(_check_wstack_psf)


def _mut_vis2dirty_off_by_one(real):
    """The image centre one pixel off (`(i - n/2 + 1) dx`)."""

    def mutant(**kw):
        return real(**{**kw, "center_x": kw.get("center_x", 0.0) + kw["pixsize_x"]})

    return mutant


def _mut_vis2dirty_abs_w(real):
    """w's sign lost (`|w|`), as a flip of w applied to half the data."""

    def mutant(**kw):
        uvw = np.array(kw["uvw"], np.float64)
        uvw[:, 2] = np.abs(uvw[:, 2])
        return real(**{**kw, "uvw": uvw})

    return mutant


def _mut_invert_trim(real):
    """The padded grid trimmed one pixel off."""

    def mutant(*a, **kw):
        out = real(*a, **kw)
        return {**out, "psf": np.roll(out["psf"], 1, axis=1)}

    return mutant


@pytest.mark.mutation
@pytest.mark.parametrize(
    "module, name, wrap, check",
    [
        (
            core_wgridder,
            "vis2dirty",
            _mut_vis2dirty_off_by_one,
            _check_psf_point_symmetric,
        ),
        (core_wgridder, "vis2dirty", _mut_vis2dirty_abs_w, _check_psf_w),
        (core_grid, "invert", _mut_invert_trim, _check_wstack_psf),
    ],
    ids=["off-by-one-centre", "w-sign-lost", "wstack-trim-off-by-one"],
)
def test_psf_mutants(module, name, wrap, check, monkeypatch):
    _with(module, name, monkeypatch, wrap)
    _bites(check)
