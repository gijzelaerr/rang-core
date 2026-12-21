# SPDX-License-Identifier: MIT
"""Issue #535 (research/sd-start-535.md): from the zero start, an offset
beyond +-90 degrees turns the first delay steps away from the truth and the
delay ends on the first sidelobe (1.43 / bandwidth); `offset_at_zero` (Sd
`start: offset`) starts each offset from its refant baselines at zero delay.
Off (the default) is unchanged."""

import numpy as np
import pytest
from snel import cal_delay, cal_selfcal, core_config
from test_cal_delay import run, simulate

OPTS = {
    "kind": "delay_and_offset",
    "refant": 0,
    "casa_rules": False,
    "initial_estimate": False,
    "max_iterations": 100,
}
SIDELOBE_NS = 1.43 / 0.856


def with_offsets(s, phi):
    """`s` with per antenna and hand phases `phi` (ant, 2) on every row."""
    out = dict(s)
    g = np.exp(1j * np.asarray(phi))
    gp, gq = g[s["a1"]], g[s["a2"]]
    data = s["data"].astype(complex)
    for c, (i, j) in enumerate(((0, 0), (0, 1), (1, 0), (1, 1))):
        data[..., c] *= (gp[:, i] * np.conj(gq[:, j]))[:, None]
    out["data"] = data.astype(np.complex64)
    return out


@pytest.fixture(scope="module")
def case():
    s = simulate(nant=6, ntime=1, nchan=64, scale=0.6, seed=535)
    phi = np.zeros((6, 2))
    phi[3, 0] = np.radians(170.0)  # the captured start
    phi[4, 1] = np.radians(-40.0)  # within +-90: both starts converge
    return with_offsets(s, phi)


def test_zero_start_falls_into_the_sidelobe_and_the_offset_start_does_not(case):
    want = case["tau"][0] - case["tau"][0, 0:1]
    zero = run(case, **OPTS)
    at_zero = run(case, offset_at_zero=True, **OPTS)
    err_zero = np.abs(zero.delays[0, 0] - want)
    err_at = np.abs(at_zero.delays[0, 0] - want)
    assert abs(err_zero[3, 0] - SIDELOBE_NS) < 0.1
    assert err_at.max() < 1e-4
    assert at_zero.settings["offset_at_zero"] is True
    assert "offset_at_zero" not in zero.settings


def test_off_is_the_zero_start_bit_for_bit(case):
    a = run(case, **OPTS)
    b = run(case, offset_at_zero=False, **OPTS)
    for k in ("delays", "offsets", "gains"):
        assert np.array_equal(getattr(a, k), getattr(b, k)), k
    assert a.settings == b.settings


@pytest.mark.parametrize(
    "bad",
    [
        {"initial_estimate": True},
        {"casa_rules": True},
        {"kind": "delay"},
    ],
)
def test_refused_where_it_does_not_apply(case, bad):
    with pytest.raises(ValueError, match="offset_at_zero"):
        run(case, offset_at_zero=True, **{**OPTS, **bad})


def test_the_sd_term_key():
    raw = {"version": 1, "fields": {"target": ["T"]},
           "selfcal": {"terms": [{"type": "Sd", "start": "offset"}]}}  # fmt: skip
    config, errors = core_config.resolve(raw)
    assert not errors, errors
    assert config["selfcal"]["terms"][0]["start"] == "offset"
    raw["selfcal"]["terms"][0] = {"type": "Sd"}
    config, errors = core_config.resolve(raw)
    assert not errors and "start" not in config["selfcal"]["terms"][0]
    raw["selfcal"]["terms"][0] = {"type": "Sp", "start": "offset"}
    _, errors = core_config.resolve(raw)
    assert errors
    with pytest.raises(ValueError, match="Sd terms only"):
        cal_selfcal.solve(
            "x.ms", {"type": "Sp", "start": "offset"}, rows=[0], field_id=0
        )
    assert cal_delay.solve.__doc__.count("offset_at_zero") >= 1


def test_start_phases_are_folded_back_into_the_solution(case):
    """Amendment 1 (section 6): starting from given phases, the solution's
    offsets and gains include them; from the true phases the sidelobe start
    is gone."""
    want = case["tau"][0] - case["tau"][0, 0:1]
    phi = np.zeros((1, 6, 2))
    phi[0, 3, 0] = np.radians(170.0)
    phi[0, 4, 1] = np.radians(-40.0)
    sol = run(case, start_phases=phi, return_gains=True, **OPTS)
    assert np.abs(sol.delays[0, 0] - want).max() < 1e-4
    plain = run(case, offset_at_zero=True, return_gains=True, **OPTS)
    assert np.abs(np.angle(sol.gains / plain.gains)).max() < 1e-4
    assert sol.settings["start_phases"] is True
    with pytest.raises(ValueError, match="start_phases"):
        run(case, start_phases=phi, offset_at_zero=True, **OPTS)


def test_the_sd_start_phase_key():
    raw = {"version": 1, "fields": {"target": ["T"]},
           "selfcal": {"terms": [{"type": "Sd", "start": "phase"}]}}  # fmt: skip
    config, errors = core_config.resolve(raw)
    assert not errors and config["selfcal"]["terms"][0]["start"] == "phase"
