# SPDX-License-Identifier: MIT
"""Issue #185: `uvcontsub_flagger` `transform_precision: complex64` reproduces
Tricolour's NumPy fft/ifft round trip (research/tricolour-exact-185.md)."""

import sys
from pathlib import Path

import numpy as np
import pytest
from rang import core, core_flag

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


def _tricolour_step(vis, flags, or_from, taylor_degrees=20, sigma=5):
    """Tricolour 0.2.1's published `uvcontsub_flagger` loop, in NumPy."""
    nbl, ncorr, ntime, nfreq = vis.shape
    vis = vis.reshape(nbl * ncorr, ntime, nfreq)
    result = flags.reshape(nbl * ncorr, ntime, nfreq).copy()
    for mi in range(5):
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
            resid = np.abs(vis[cp] - smooth[None, :]).real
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
