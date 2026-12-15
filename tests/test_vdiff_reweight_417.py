# SPDX-License-Identifier: MIT
"""Issue #417 (research/vdiff-reweight-417.md): `apply.reweight.mode:
stokes_v_diff` estimates the noise from adjacent dumps' V differences, which
cancel slowly varying V and keep the noise's variance."""

import numpy as np
import pytest
from rang import core_config, reweight


def test_differences_pair_each_row_with_the_previous_dump_of_its_group():
    v = np.array([[1.0], [10.0], [3.0], [30.0], [6.0]], np.complex128)
    ok = np.ones(v.shape, bool)
    group = np.array([0, 1, 0, 1, 0])
    times = np.array([0.0, 0.0, 8.0, 8.0, 16.0])
    d, good = reweight.differenced(v, ok, group, times)
    s = np.sqrt(2.0)
    assert np.allclose(d[:, 0], [0, 0, 2 / s, 20 / s, 3 / s])
    assert good[:, 0].tolist() == [False, False, True, True, True]
    # A flag on either sample invalidates the difference.
    ok[2] = False
    _, good = reweight.differenced(v, ok, group, times)
    assert good[:, 0].tolist() == [False, False, False, True, False]
    # Rows out of time order are put in order first.
    perm = [4, 3, 2, 1, 0]
    d2, _ = reweight.differenced(
        v[perm], np.ones(v.shape, bool), group[perm], times[perm]
    )
    assert np.allclose(d2[::-1][:, 0], [0, 0, 2 / s, 20 / s, 3 / s])


def test_a_group_of_one_dump_uses_channel_differences():
    v = np.array([[1.0, 4.0, 9.0]], np.complex128)
    d, good = reweight.differenced(v, np.ones(v.shape, bool), np.array([0]), [0.0])
    assert np.allclose(d[0], [3 / np.sqrt(2), 5 / np.sqrt(2), 0])
    assert good[0].tolist() == [True, True, False]


def test_slow_v_cancels_and_the_noise_variance_stays():
    rng = np.random.default_rng(417)
    nt, nchan = 400, 64
    t = np.arange(nt) * 8.0
    sky = 3.0 * np.cos(2 * np.pi * t / 600.0)[:, None] * np.ones(nchan)
    noise = (
        rng.normal(size=(nt, nchan)) + 1j * rng.normal(size=(nt, nchan))
    ) / np.sqrt(2)
    v = sky + noise
    ok = np.ones(v.shape, bool)
    d, good = reweight.differenced(v, ok, np.zeros(nt, np.int64), t)
    var_v = np.var(v)  # the sky's 4.5 on top of the noise's 1
    var_d = np.mean(np.abs(d[good]) ** 2)
    assert var_v > 4.0
    assert abs(var_d - 1.0) < 0.05


def test_the_mode_is_a_choice_and_off_stays_the_default():
    raw = {"version": 1, "fields": {"fcal": ["A"]},
           "calibrate": {"primary": {"terms": [{"type": "G", "name": "G"}]}}}  # fmt: skip
    config, errors = core_config.resolve(raw)
    assert not errors and config["apply"]["reweight"]["mode"] == "off"
    raw["apply"] = {"reweight": {"mode": "stokes_v_diff"}}
    config, errors = core_config.resolve(raw)
    assert not errors and config["apply"]["reweight"]["mode"] == "stokes_v_diff"
    assert reweight.Settings(mode="stokes_v_diff").mode == "stokes_v_diff"
    with pytest.raises(ValueError):
        reweight.Settings(mode="stokes_v_sum").check()
