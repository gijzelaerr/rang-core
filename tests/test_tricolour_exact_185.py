# SPDX-License-Identifier: MIT
"""Issue #185: `uvcontsub_flagger` `transform_precision: complex64` reproduces
Tricolour's NumPy fft/ifft round trip (research/tricolour-exact-185.md)."""

import sys
from pathlib import Path

import numpy as np
import pytest
from snel import core, core_flag

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "research/results/tricolour-exact-185"))
import step185

pytestmark = pytest.mark.skipif(
    int(np.__version__.split(".")[0]) < 2, reason="NumPy 2 fft semantics"
)


@pytest.mark.parametrize("n", [1, 6, 30, 64, 1000, 1024, 3840, 4096])
def test_port_matches_numpy_bit_for_bit(n):
    ext = core.extension()
    rng = np.random.default_rng(n)
    x = (rng.standard_normal(n) + 1j * rng.standard_normal(n)) * 37.0
    x = x.astype(np.complex64)
    back = x.copy()
    ext.pocketfft_c32(back.view(np.float32), float(np.float32(1.0 / n)), False)
    assert np.array_equal(back, np.fft.ifft(x))
    fwd = x.astype(np.complex128)
    ext.pocketfft_c64(fwd.view(np.float64), 1.0, True)
    assert np.array_equal(fwd.astype(np.complex64), np.fft.fft(x))


def test_port_refuses_other_primes():
    ext = core.extension()
    with pytest.raises(ValueError):
        ext.pocketfft_c32(np.zeros(14, np.float32), 1.0, True)


def fma_abs(z):
    """NumPy's complex64 `abs` with FMA (issue #548): `L * sqrt(fma(r, r, 1))`
    in float32, computed exactly here whatever this CPU's NumPy dispatches."""
    z = np.asarray(z, np.complex64)
    a, b = np.abs(z.real), np.abs(z.imag)
    large, small = np.maximum(a, b), np.minimum(a, b)
    with np.errstate(all="ignore"):
        r = (small / large).astype(np.float32)
    r64 = r.astype(np.float64)
    r2 = r64 * r64  # exact: 48 significant bits
    t = r2 + 1.0  # float64, then rounded to float32 below
    t32 = t.astype(np.float32)
    # Double rounding: where the float64 sum sits on a float32 midpoint,
    # round by the exact r² against it.
    other = np.nextafter(
        t32, np.where(t > t32, np.float32(np.inf), np.float32(-np.inf))
    )
    mid = (t32.astype(np.float64) + other.astype(np.float64)) / 2 == t
    up, down = np.maximum(t32, other), np.minimum(t32, other)
    t32 = np.where(mid & (r2 > t - 1.0), up, np.where(mid & (r2 < t - 1.0), down, t32))
    out = (large * np.sqrt(t32)).astype(np.float32)
    out = np.where(large == 0, np.float32(0), out)
    out = np.where(np.isnan(a) | np.isnan(b), np.float32(np.nan), out)
    return np.where(np.isinf(a) | np.isinf(b), np.float32(np.inf), out)


def hypot_abs(z):
    """The float64 mode's modulus, libm `hypotf`."""
    z = np.asarray(z, np.complex64)
    return np.hypot(z.real, z.imag)


def _tricolour_step(
    vis, flags, or_from, taylor_degrees=20, sigma=5, cycles=5, modulus=fma_abs
):
    """Tricolour 0.2.1's published `uvcontsub_flagger` loop, in NumPy, with
    the residual modulus `modulus` (NumPy's FMA kernel, as on MeerKAT hosts)."""
    nbl, ncorr, ntime, nfreq = vis.shape
    vis = vis.reshape(nbl * ncorr, ntime, nfreq)
    result = flags.reshape(nbl * ncorr, ntime, nfreq).copy()
    for mi in range(cycles):
        scratch = vis.copy()
        for cp in range(vis.shape[0]):
            if result[cp].all():
                continue
            scratch[result] = np.nan
            with np.errstate(all="ignore"):
                avg = np.nanmean(scratch[cp], axis=0)
            avg[np.isnan(avg)] = 0.0
            fft = np.fft.fft(avg)
            fft[taylor_degrees:] = 0
            smooth = np.fft.ifft(fft)
            resid = modulus(vis[cp] - smooth[None, :])
            masked = resid.copy()
            masked[result[cp]] = np.nan
            diff = np.abs(np.abs(masked) - np.nanmedian(np.abs(masked)))
            new = resid > sigma * np.nanmedian(np.abs(diff))
            result[cp] = (result[cp] | new) if mi >= or_from else new
    return result.reshape(nbl, ncorr, ntime, nfreq)


class _quiet:
    def __enter__(self):
        import warnings

        self._w = warnings.catch_warnings()
        self._w.__enter__()
        warnings.simplefilter("ignore", RuntimeWarning)

    def __exit__(self, *exc):
        self._w.__exit__(*exc)


def _run(data, flags, a1, a2, times, nchan, **kwargs):
    pos = np.array([[0, 0, 0], [100, 0, 0], [0, 250, 0], [400, 300, 0]], float)
    strategies = [
        {"name": "input", "task": "combine_with_input_flags", "kwargs": {}},
        {"name": "uv", "task": "uvcontsub_flagger", "kwargs": kwargs},
    ]
    freq = 1.284e9 + 208984.375 * np.arange(nchan)
    res = core_flag.flag_rows(
        data, flags, a1, a2, times, pos, freq, np.full(nchan, 208984.375),
        [9, 10, 11, 12], strategies, masks=[],
    )  # fmt: skip
    stages = [np.array(v, bool) for v in res["stages"].values()]
    return np.asarray(res["intensity"]), stages[0], stages[1]


@pytest.mark.parametrize("seed,nchan,or_from", [(560, 256, 1), (562, 1024, 0)])
def test_complex64_step_matches_tricolour_loop(seed, nchan, or_from):
    data, flags, a1, a2, times = step185.synthetic(seed, nchan)
    vis, before, got = _run(
        data, flags, a1, a2, times, nchan,
        or_original_from_cycle=or_from, transform_precision="complex64",
    )  # fmt: skip
    with _quiet():
        want = _tricolour_step(vis.copy(), before.copy(), or_from)
    assert np.array_equal(got, want)


def test_fma_abs_is_numpys_kernel_where_numpy_takes_it():
    rng = np.random.default_rng(548)
    n = 100_000
    re = (rng.standard_normal(n) * np.exp(rng.uniform(-8, 8, n))).astype(np.float32)
    im = (rng.standard_normal(n) * np.exp(rng.uniform(-8, 8, n))).astype(np.float32)
    z = (re + 1j * im).astype(np.complex64)
    got = fma_abs(z)
    # The extension's kernel (core/src/sumthreshold.rs numpy_abs_c64) is
    # tested against NumPy 2.0.2's bits in Rust; here the reference itself
    # against the plain kernel, which differs on some values.
    large = np.maximum(np.abs(re), np.abs(im))
    r = (np.minimum(np.abs(re), np.abs(im)) / large).astype(np.float32)
    plain = (large * np.sqrt(np.float32(1) + r * r)).astype(np.float32)
    assert 0 < (got != plain).sum() < n // 20
    assert (got != hypot_abs(z)).sum() > n // 10
    numpy = np.abs(z)
    if (numpy != plain).any():  # this NumPy takes the FMA kernel
        assert np.array_equal(got, numpy)
    specials = np.array(
        [0, complex(np.inf, np.nan), complex(np.nan, 1), 5j], np.complex64
    )
    assert np.array_equal(fma_abs(specials), [0, np.inf, np.nan, 5], equal_nan=True)


def _cell_data(data, a1, a2, times, cell, value):
    """`data` with the polarised intensity of `cell` = (baseline, time,
    channel) set to `value` (only XX nonzero: Q = XX / 2)."""
    pairs = sorted(set(zip(a1.tolist(), a2.tolist(), strict=True)))
    b, t, f = cell
    rows = np.nonzero((a1 == pairs[b][0]) & (a2 == pairs[b][1]))[0]
    row = rows[np.argsort(times[rows])][t]
    out = data.copy()
    out[row, f, :] = 0
    out[row, f, 0] = 2 * np.float32(value)
    return out


def _straddle(s, thr, sign):
    """A real x, on the `sign` side of `s.real`, whose residual `x - s` is
    above `thr` by one modulus and not by the other; None if none near."""
    s = np.complex64(s)
    root = np.sqrt(max(float(thr) ** 2 - float(s.imag) ** 2, 0.0))
    x = np.float32(s.real + sign * root)
    for _ in range(64):
        x = np.nextafter(x, np.float32(-np.inf))
    for _ in range(128):
        d = np.complex64(x) - s
        if (fma_abs(d) > thr) != (hypot_abs(d) > thr):
            return x
        x = np.nextafter(x, np.float32(np.inf))
    return None


def test_complex64_cell_between_the_moduli():
    """Issue #548 T2: one cell whose residual lies between the two moduli
    at the threshold. snelkat complex64 gives the FMA-modulus loop's flags, not
    the hypotf loop's. The cell is the unflagged one nearest the threshold,
    so moving it onto the threshold barely moves the fit and the median."""
    nchan, kw = 256, {"major_cycles": 1, "or_original_from_cycle": 0}
    data, flags, a1, a2, times = step185.synthetic(560, nchan)
    b = 0
    vis, before, _ = _run(
        data, flags, a1, a2, times, nchan, transform_precision="complex64", **kw
    )
    cell = None
    for _ in range(8):
        v = vis[b, 0]
        mask = before[b, 0]
        with _quiet():
            avg = np.nanmean(np.where(mask, np.complex64(np.nan), v), axis=0)
        avg[np.isnan(avg)] = 0
        fft = np.fft.fft(avg)
        fft[20:] = 0
        smooth = np.fft.ifft(fft)
        resid = fma_abs(v - smooth[None, :])
        masked = np.where(mask, np.float32(np.nan), resid)
        with _quiet():
            med = np.nanmedian(np.abs(masked))
            thr = 5 * np.nanmedian(np.abs(np.abs(masked) - med))
        if cell is None:
            # The unflagged cells nearest the threshold, nearest first; the
            # first with a value between the moduli on its side of the fit.
            gap = np.where(mask, np.inf, np.abs(resid - thr)).ravel()
            for k in np.argsort(gap)[:64]:
                t, f = divmod(int(k), nchan)
                sign = 1.0 if v[t, f].real >= smooth[f].real else -1.0
                if _straddle(smooth[f], thr, sign) is not None:
                    cell = (t, f, sign)
                    break
            assert cell is not None, "no cell with a value between the moduli"
        x = _straddle(smooth[cell[1]], thr, cell[2])
        assert x is not None, "no value between the moduli"
        hit = (cell[1], x)
        data = _cell_data(data, a1, a2, times, (b, cell[0], cell[1]), x)
        vis, before, got = _run(
            data, flags, a1, a2, times, nchan, transform_precision="complex64", **kw
        )  # fmt: skip
        assert vis[b, 0, cell[0], cell[1]] == hit[1]
        with _quiet():
            fma = _tricolour_step(vis.copy(), before.copy(), 0, cycles=1)
            hyp = _tricolour_step(
                vis.copy(), before.copy(), 0, cycles=1, modulus=hypot_abs
            )
        if not np.array_equal(fma, hyp):
            break
    else:
        raise AssertionError("the cell did not stay between the moduli")
    assert np.array_equal(got, fma)
    assert not np.array_equal(got, hyp)
    assert fma[b, 0, cell[0], cell[1]] != hyp[b, 0, cell[0], cell[1]]


def test_float64_is_the_default():
    data, flags, a1, a2, times = step185.synthetic(561, 256)
    _, _, default = _run(data, flags, a1, a2, times, 256)
    _, _, named = _run(data, flags, a1, a2, times, 256, transform_precision="float64")
    assert np.array_equal(default, named)


def test_refusals():
    data, flags, a1, a2, times = step185.synthetic(560, 14)
    with pytest.raises(ValueError, match="prime factors"):
        _run(data, flags, a1, a2, times, 14, transform_precision="complex64")
    with pytest.raises(ValueError, match="float64 or complex64"):
        _run(data, flags, a1, a2, times, 14, transform_precision="float32")
