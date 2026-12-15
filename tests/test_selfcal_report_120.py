# SPDX-License-Identifier: MIT
"""Issue #120, part 1: the per-round selfcal quality numbers."""

from types import SimpleNamespace

import numpy as np
import pytest
from rang import selfcal_report

fits = pytest.importorskip("astropy.io.fits")


def _write(path, data):
    fits.PrimaryHDU(data[None, None].astype(np.float32)).writeto(path)


def test_image_quality_reads_residual_image_and_model(tmp_path):
    rng = np.random.default_rng(120)
    n = 200
    y, x = np.ogrid[:n, :n]
    rad = np.hypot(y - (n - 1) / 2, x - (n - 1) / 2) / n
    residual = rng.normal(size=(n, n)) * np.where(rad < 0.25, 1.0, 2.0)
    image = residual.copy()
    image[100, 100] = 500.0
    model = np.zeros((n, n))
    model[100, 100], model[10, 10] = 3.0, -0.5
    prefix = tmp_path / "r"
    _write(f"{prefix}-residual.fits", residual)
    _write(f"{prefix}-image.fits", image)
    _write(f"{prefix}-model.fits", model)
    q = selfcal_report.image_quality(prefix)
    assert q["residual_rms_inner"] == pytest.approx(1.0, rel=0.1)
    assert q["residual_rms_outer"] == pytest.approx(2.0, rel=0.1)
    assert q["peak"] == pytest.approx(500.0)
    assert q["peak_over_rms"] == pytest.approx(500.0 / q["residual_rms"])
    assert q["model_flux"] == pytest.approx(2.5)
    assert q["model_negative_flux"] == pytest.approx(-0.5)
    # MFS names with several channels; missing files leave their numbers out
    assert selfcal_report.image_quality(prefix, channels_out=4) == {}


def test_gain_quality_finds_the_noisy_antenna():
    rng = np.random.default_rng(1)
    g = np.exp(1j * rng.normal(0, np.radians(2), (20, 1, 4, 2)))
    g[:, :, 2, :] = np.exp(1j * rng.normal(0, np.radians(20), (20, 1, 2)))
    flags = np.zeros(g.shape, bool)
    flags[0, :, 0, :] = True
    q = selfcal_report.gain_quality(SimpleNamespace(gains=g, flags=flags, clipped=3))
    assert q["phase_rms_worst_antenna"] == 2
    assert 15 < q["phase_rms_deg_max"] < 25
    assert q["phase_rms_deg_median"] < 5
    assert q["flagged_fraction"] == pytest.approx(1 / 80)
    assert q["clipped"] == 3
