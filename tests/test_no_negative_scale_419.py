# SPDX-License-Identifier: MIT
"""`-no-negative-from-scale` through `rang._core.multiscale_image` (issue #419,
research/no-negative-scale-419.md): off and above every scale it is the default to the bit; on, the
broad scales pick no negative component."""

import numpy as np
import pytest

_core = pytest.importorskip("rang._core")


def _bm(model, psf2n):
    from scipy.signal import fftconvolve

    n = model.shape[0]
    return fftconvolve(model, psf2n, mode="full")[n : 2 * n, n : 2 * n]


def _run(**kw):
    n = 128
    y, x = np.mgrid[-n:n, -n:n].astype(float)
    psf2n = np.exp(-(x**2 + y**2) / (2 * 1.5**2))
    yy, xx = np.mgrid[0:n, 0:n].astype(float)
    sky = np.exp(-((yy - 60) ** 2 + (xx - 70) ** 2) / (2 * 6.0**2))
    sky *= 1.0 / sky.sum()
    sky[40, 30] += 0.5
    sky[90, 90] -= 0.05
    dirty = _bm(sky, psf2n)
    mask = np.zeros((n, n), np.uint8)
    mask[8:-8, 8:-8] = 1
    model = np.zeros((n, n))
    residual = np.zeros((n, n))
    rec = _core.multiscale_image(
        n, np.ascontiguousarray(dirty), np.ascontiguousarray(psf2n), mask, 1e-3,
        0.1, 5000, 50, [0.0, 4.0, 8.0, 16.0], 0, 0.6, 0.2, 1.0, 16, model, residual, **kw,
    )  # fmt: skip
    return model, residual, rec


def test_off_and_above_every_scale_is_the_default():
    model, residual, _ = _run()
    m2, r2, _ = _run(no_negative_from_scale="17")
    assert np.array_equal(model, m2)
    assert np.array_equal(residual, r2)


def test_broad_scales_positive_compact_signed():
    # The negative point source needs a signed scale 0: -no-negative leaves it in the residual,
    # the bound at 4 pixels cleans it.
    model, residual, rec = _run(no_negative_from_scale="4")
    assert rec["end"] in ("normal", "stalled")
    assert model.min() < -0.04
    assert abs(model.sum() - 1.45) <= 0.02 * 1.45
    assert np.abs(residual[8:-8, 8:-8]).max() < 2e-3
    m1, r1, _ = _run(allow_negative=False)
    assert m1.min() >= -1e-12
    assert np.abs(r1[8:-8, 8:-8]).max() > 0.04


def test_bad_bound_refused():
    for bad in ("0", "-1", "abeams"):
        with pytest.raises(ValueError):
            _run(no_negative_from_scale=bad)
