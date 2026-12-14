# SPDX-License-Identifier: MIT
"""Issue #100: K's opt-in CASA FFT estimator (`estimator: casa`,
`rang.cal_kfft`); against CASA 6.7.6.14 in research/k-casa-fft-100.md."""

import numpy as np
import pytest
from rang import cal_delay, cal_kfft, core_config
from test_cal_delay import run, simulate, with_offsets


def test_fft_peak_delay_recovers_a_phase_ramp():
    nchan, df = 64, 1e6
    nu = np.arange(nchan) * df
    for tau in (0.0, 3.3e-9, -41.7e-9, 100e-9):
        s = np.exp(2j * np.pi * tau * nu)
        got = cal_kfft.fft_peak_delay(s, df)
        # the parabola's bias is far below one padded bin, 1 / (8 nchan df)
        assert abs(got - tau) < 0.05 / (cal_kfft.PAD * nchan * df), tau


@pytest.mark.parametrize("refant", [0, 2])
def test_casa_kind_recovers_referenced_delays_and_ignores_offsets(refant):
    s = with_offsets(simulate(nchan=256, scale=8.0))
    sol = run(s, refant=refant, kind="casa")
    want = s["tau"] - s["tau"][:, refant : refant + 1]
    assert not sol.flags.any()
    # FFT peak plus parabola on noise-free data: within 0.01 ns
    assert np.abs(sol.delays[:, 0] - want).max() < 0.01
    assert np.all(sol.delays[:, 0, refant] == 0)
    assert np.all(sol.offsets == 0) and sol.iterations == 0
    assert sol.settings["kind"] == "casa" and sol.settings["fft_padding"] == 8


def test_casa_kind_flags_antennas_without_a_baseline_to_the_refant():
    s = simulate(nant=5, ntime=2, nchan=32)
    s["flag"][(s["a1"] == 0) & (s["a2"] == 3) & (s["tb"] == 1)] = True
    sol = run(s, refant=0, kind="casa")
    assert sol.flags[1, 0, 3].all() and not sol.flags[0, 0, 3].any()
    # the refant without data: the whole interval flagged, as CASA
    s = simulate(nant=5, ntime=2, nchan=32)
    s["flag"][((s["a1"] == 0) | (s["a2"] == 0)) & (s["tb"] == 0)] = True
    sol = run(s, refant=0, kind="casa")
    assert sol.flags[0].all() and not sol.flags[1].any()


def test_casa_kind_refuses_gains():
    s = simulate(nant=3, ntime=1, nchan=8)
    with pytest.raises(ValueError, match="no per-channel gains"):
        run(s, refant=0, kind="casa", return_gains=True)
    counts, error, ngain = run(s, refant=0, kind="casa", trace=True)
    assert error is None and counts[:, 0].min() == ngain  # a replay stops at once


def _terms(text):
    raw = core_config.loads("version: 1\ncalibrate:\n  primary:\n    terms:\n" + text)
    return core_config.resolve(raw)


def test_config_estimator_casa_for_k_only_when_given():
    plain, errors = _terms("      - {type: K, solint: inf}\n")
    assert not errors and "estimator" not in plain["calibrate"]["primary"]["terms"][0]
    casa, errors = _terms("      - {type: K, solint: inf, estimator: casa}\n")
    assert not errors
    assert casa["calibrate"]["primary"]["terms"][0]["estimator"] == "casa"
    assert core_config.stage_hash(casa, "calibrate") != core_config.stage_hash(
        plain, "calibrate"
    )
    _, errors = _terms("      - {type: K, solint: inf, estimator: refined}\n")
    assert any("K takes casa only" in text for _, text in errors)


def test_casa_kind_is_a_kind():
    assert "casa" in cal_delay.KINDS
