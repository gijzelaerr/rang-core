# SPDX-License-Identifier: MIT
"""The wgpu gridder of big-plan task X2 (research/x2-wgpu.md): device
selection, the clean failure without the feature or an adapter, and, where a
GPU is usable, agreement with the CPU path. The GPU tests skip on hosts
without the feature or without an adapter, such as WSL; with
`RANG_REQUIRE_GPU=1` (the scheduled GPU parity run, tools/gpu_parity.py)
they fail instead (issue #368).

Bounds (issue #389): f64 1e-12 of the peak is the frozen criterion 7 of
research/x2-wgpu.md for a small inversion against the CPU; f32 1e-4 is
docs/limits.md's."""

import math
import os

import numpy as np
import pytest
from rang import core_grid

C_LIGHT = 299792458.0
F64_BOUND = 1e-12  # research/x2-wgpu.md criterion 7 (frozen)
F32_BOUND = 1e-4  # docs/limits.md


def _no_gpu(reason):
    """Skip, or fail under RANG_REQUIRE_GPU=1."""
    if os.environ.get("RANG_REQUIRE_GPU") == "1":
        pytest.fail(f"RANG_REQUIRE_GPU=1 but the GPU test cannot run: {reason}")
    pytest.skip(reason)


def _gpu_or_skip(precision):
    available, reason = core_grid.gpu_available()
    if not available:
        _no_gpu(f"no GPU gridder: {reason}")
    if precision == "f64" and "SHADER_F64 yes" not in reason:
        _no_gpu(f"adapter without f64: {reason}")


def _point_source(nrow=150, nchan=3, seed=11):
    rng = np.random.default_rng(seed)
    angle = rng.uniform(0, 2 * math.pi, nrow)
    radius = rng.uniform(20.0, 400.0, nrow)
    uvw = np.stack(
        [radius * np.cos(angle), radius * np.sin(angle), rng.uniform(-30, 30, nrow)],
        axis=1,
    )
    frequencies = np.array([1.0e9, 1.2e9, 1.4e9])[:nchan]
    l, m = 4 * 30 * core_grid.ARCSEC, -3 * 30 * core_grid.ARCSEC
    n = math.sqrt(1 - l * l - m * m)
    lam = C_LIGHT / frequencies
    phase = (
        2
        * math.pi
        * (uvw[:, 0:1] * l + uvw[:, 1:2] * m + uvw[:, 2:3] * (n - 1))
        / lam[None, :]
    )
    data = np.exp(1j * phase).astype(np.complex64)
    weights = rng.uniform(0.5, 1.5, (nrow, nchan)).astype(np.float32)
    weights[rng.random((nrow, nchan)) < 0.1] = 0
    imaging = rng.uniform(0.2, 2.0, (nrow, nchan)).astype(np.float32)
    settings = {"width": 64, "height": 60, "scale_arcsec": 30.0, "w_layers": 12}
    return (uvw, frequencies, data, weights, imaging), settings


def test_device_and_precision_resolution(monkeypatch):
    monkeypatch.delenv(core_grid.DEVICE_ENV, raising=False)
    monkeypatch.delenv(core_grid.PRECISION_ENV, raising=False)
    assert core_grid.resolve_device() == "cpu"
    assert core_grid.resolve_precision() == "f64"
    monkeypatch.setenv(core_grid.DEVICE_ENV, "GPU")
    monkeypatch.setenv(core_grid.PRECISION_ENV, "f32")
    assert core_grid.resolve_device() == "gpu"
    assert core_grid.resolve_precision() == "f32"
    assert core_grid.resolve_device("cpu") == "cpu"
    monkeypatch.setenv(core_grid.DEVICE_ENV, "cuda")
    with pytest.raises(ValueError, match="RANG_GRIDDER_DEVICE"):
        core_grid.resolve_device()
    with pytest.raises(ValueError, match="RANG_GRIDDER_GPU_PRECISION"):
        core_grid.resolve_precision("f16")


def test_cpu_default_ignores_the_gpu(monkeypatch):
    args, settings = _point_source()
    monkeypatch.delenv(core_grid.DEVICE_ENV, raising=False)
    default = core_grid.invert(*args, **settings)
    monkeypatch.setenv(core_grid.DEVICE_ENV, "cpu")
    explicit = core_grid.invert(*args, **settings)
    assert "gpu" not in default
    assert np.array_equal(default["dirty"], explicit["dirty"])
    assert np.array_equal(default["psf"], explicit["psf"])


def test_gpu_request_fails_cleanly_without_feature_or_adapter():
    available, reason = core_grid.gpu_available()
    if available:
        pytest.skip(f"a GPU is usable here ({reason})")
    args, settings = _point_source()
    with pytest.raises(RuntimeError):
        core_grid.invert(*args, **settings, device="gpu")
    assert reason


@pytest.mark.parametrize(
    ("precision", "tolerance"), [("f64", F64_BOUND), ("f32", F32_BOUND)]
)
def test_gpu_matches_cpu(precision, tolerance):
    _gpu_or_skip(precision)
    args, settings = _point_source()
    cpu = core_grid.invert(*args, **settings, device="cpu")
    gpu = core_grid.invert(*args, **settings, device="gpu", precision=precision)
    norm = "psf_normalization"
    assert abs(gpu["stats"][norm] / cpu["stats"][norm] - 1) <= tolerance
    assert {k: v for k, v in gpu["stats"].items() if k != norm} == {
        k: v for k, v in cpu["stats"].items() if k != norm
    }
    assert gpu["gpu"]["precision"] == precision
    for kind in ("dirty", "psf"):
        peak = np.abs(cpu[kind]).max()
        assert np.abs(gpu[kind] - cpu[kind]).max() <= tolerance * peak
    again = core_grid.invert(*args, **settings, device="gpu", precision=precision)
    assert np.array_equal(again["dirty"], gpu["dirty"])
    assert again["gpu"]["context_s"] == 0.0
    assert again["gpu"]["compile_s"] == 0.0


def test_psf_normalization_counter_clause():
    """Criterion 4 of research/x2-wgpu.md froze all eight stats entries as
    exactly equal to the CPU's. On the C, K and whole-array inputs the
    eighth, `psf_normalization` (1 / PSF centre, from the GPU PSF), differs
    by 2-4e-16 ("fails as frozen", deviation 6). On this input it is
    bit-equal (measured 2026-12-09, RTX 4070 Ti, Vulkan), so the clause is
    asserted in full here: a change shows either way, and the known failure
    stays recorded on the inputs where it occurs (issue #389)."""
    _gpu_or_skip("f64")
    args, settings = _point_source()
    cpu = core_grid.invert(*args, **settings, device="cpu")
    gpu = core_grid.invert(*args, **settings, device="gpu", precision="f64")
    assert gpu["stats"] == cpu["stats"]


def test_gpu_padding_picks_sizes_the_gpu_fft_takes():
    """Issue #400: WSClean's padded size where the GPU FFT takes it, the
    next supported multiple of four otherwise (mirrored in Rust by
    `radices_take_exactly_the_python_mirror_primes`)."""
    assert core_grid.padded_size(2048) == 2460
    assert not core_grid.gpu_fft_supported(2460)
    assert core_grid.gpu_fft_supported(2464) and core_grid.gpu_fft_supported(2400)
    assert core_grid.padded_size(2048, core_grid.gpu_padding(2048)) == 2464
    assert core_grid.gpu_padding(2000) == 1.2  # T5's amended size: unchanged
    for n in range(8, 3000, 7):
        factor = core_grid.gpu_padding(n)
        size = core_grid.padded_size(n, factor)
        assert factor >= 1.2 and size % 4 == 0, n
        assert core_grid.gpu_fft_supported(size), n
        assert all(
            not core_grid.gpu_fft_supported(s)
            for s in range(core_grid.padded_size(n), size, 4)
        ), n


def test_lightcurve_snapshot_pads_for_the_gpu():
    """Issue #400: a lightcurve snapshot whose WSClean padding (56 px: 68 =
    4 x 17) the GPU FFT refuses runs on the GPU at the padded size
    `gpu_padding` picks, within T5's 1e-6 of the CPU w-stacking at the same
    size (research/ts-p1.md 13.3)."""
    from rang import lightcurve

    _gpu_or_skip("f64")
    (uvw, frequencies, data, weights, _), _ = _point_source()
    assert not core_grid.gpu_fft_supported(core_grid.padded_size(56))
    args = (uvw, frequencies, data, weights, 56, 30.0)
    cpu = lightcurve.snapshot(*args, gridder="wstack", device="cpu")
    gpu = lightcurve.snapshot(*args, gridder="wstack", device="gpu")
    peak = np.abs(cpu).max()
    assert np.abs(gpu - cpu).max() <= 1e-6 * peak
