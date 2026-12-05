# SPDX-License-Identifier: MIT
"""The compact scaled beam (issue #61): fit recovery on a synthetic beam,
storage round trip, channel split and the baselines' normalisation."""

import numpy as np
import pytest
from rang import beam_compact as bc


def _truth(n_freq=12):
    step = 0.125
    origin = -4.0
    g = origin + step * np.arange(65)
    x, y = np.meshgrid(g, g)
    base = np.exp(-0.5 * ((x - 0.05) ** 2 + y**2) / 0.6**2) + 0.01 * np.exp(
        -0.5 * (np.hypot(x, y) - 2.0) ** 2 / 0.2**2
    )
    freq = np.linspace(900e6, 1600e6, n_freq)
    shift_x = 0.01 * np.sin(np.arange(n_freq))
    shift_y = -0.01 * np.cos(np.arange(n_freq))
    shift_x[-1] = shift_y[-1] = 0.0
    return bc.ScaledBeam(base, origin, step, freq, freq / freq[-1], shift_x, shift_y)


def test_fit_recovers_a_synthetic_scaled_beam():
    truth = _truth()
    margin = -4.0 + 0.25 * np.arange(32)
    margin = margin - margin[16]
    x, y = np.meshgrid(margin, margin)
    power = np.stack([truth.power(x, y, f) for f in truth.freq_hz])
    model = bc.fit_scaled_beam(
        power, truth.freq_hz, margin, factor=2, lam=1e-5, rounds=3
    )
    assert np.max(np.abs(model.scale - truth.scale)) < 5e-3
    for f in (950e6, 1234e6):
        err = model.power(x, y, f) - truth.power(x, y, f)
        assert np.sqrt(np.mean(err**2)) < 3e-3


def test_save_load_round_trip(tmp_path):
    truth = _truth()
    path = tmp_path / "beam.npz"
    truth.save(path)
    back = bc.ScaledBeam.load(path)
    assert back.step == truth.step and back.origin == truth.origin
    np.testing.assert_allclose(back.base, truth.base, rtol=1e-6)
    np.testing.assert_allclose(back.scale, truth.scale, rtol=1e-6)
    assert truth.nbytes() == 4 * (65 * 65 + 4 * 12) + 8


def test_params_interpolate_and_extrapolate_linearly():
    truth = _truth()
    s, _, _ = truth.params([800e6, 1200e6, 1700e6])
    np.testing.assert_allclose(s, np.array([800, 1200, 1700]) / 1600.0, rtol=1e-12)


def test_power_is_one_at_the_origin():
    truth = _truth()
    assert truth.power(np.zeros(1), np.zeros(1), 1.1e9)[0] == pytest.approx(1.0)
    assert bc.gaussian_power(0.0, 0.0, 1.1e9) == pytest.approx(1.0)


def test_split_channels_follows_the_frozen_rule():
    usable = np.arange(900)
    good = np.ones(900, bool)
    good[500] = False
    split = bc.split_channels(usable, good)
    assert len(split["edge"]) == 32
    assert set(split["interior"]).isdisjoint(split["fit"])
    assert 64 in split["interior"] and 95 in split["interior"] and 96 in split["fit"]
    assert 500 in split["dropped"] and 500 not in split["fit"]
    assert set(split["validation"]) <= set(split["fit"])
    assert len(split["fit"]) + len(split["interior"]) + len(split["edge"]) == 899


def test_gambit_transform_identity():
    base = np.arange(16.0).reshape(4, 4)
    np.testing.assert_allclose(bc.gambit_power(base, 1.0, 0.0, 0.0), base)
    np.testing.assert_allclose(bc.gambit_power(base, 1.0, 0.0, 0.0, 1), base.T)
