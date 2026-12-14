# SPDX-License-Identifier: MIT
"""Issue #101: K's delay error (PARAMERR) against the scatter of the
delays over noise draws, `calibrate.k_error` diagonal (default) and
sandwich, on seeded simulated arrays (tests/test_cal_delay.py's)."""

import numpy as np
import pytest
from rang import cal_delay, core_config
from test_cal_delay import run, simulate, with_offsets

TIGHT = {"stop_fraction": 1.0, "stop_criterion": 1e-12, "max_iterations": 200}


def edge_noise(nchan):
    """Noise rising to 16x at the band edges: a bandpass falling to 0.25
    there, its correction applied and the weights left at one."""
    u = (np.arange(nchan) + 0.5) / nchan * 2 - 1
    b = 1 - 0.75 * u**8
    return 1 / b**2


def error_over_scatter(k_error, profile, nseed=40, refant=2):
    nchan, devs, errs = 64, [], []
    for seed in range(nseed):
        s = with_offsets(simulate(nchan=nchan, seed=500 + seed), seed=seed)
        rng = np.random.default_rng(9000 + seed)
        shape = s["data"].shape
        noise = rng.normal(size=shape) + 1j * rng.normal(size=shape)
        s["data"] = (s["data"] + 0.3 * profile(nchan)[:, None] * noise).astype(
            np.complex64
        )
        sol = run(s, refant=refant, kind="delay_and_offset", k_error=k_error, **TIGHT)
        assert not sol.flags.any()
        devs.append(sol.delays[:, 0] - (s["tau"] - s["tau"][:, refant : refant + 1]))
        errs.append(sol.err[:, 0])
    dev, err = np.concatenate(devs), np.concatenate(errs)  # (sample, ant, hand)
    assert np.all(err[:, refant] == 0) or k_error == "diagonal"
    others = [a for a in range(dev.shape[1]) if a != refant]
    scatter = dev[:, others].std(0, ddof=1)
    rms = np.sqrt((err[:, others] ** 2).mean(0))
    return rms / scatter


@pytest.mark.parametrize(
    "name, profile",
    [("flat", lambda n: np.ones(n)), ("edge", edge_noise)],
)
def test_sandwich_errors_match_the_scatter(name, profile):
    new = error_over_scatter("sandwich", profile)
    old = error_over_scatter("diagonal", profile)
    assert 0.85 < new.mean() < 1.15, (name, new, old)
    assert np.all((new > 0.7) & (new < 1.4)), (name, new)
    assert old.mean() < new.mean()  # the diagonal error is low


def test_default_is_unchanged_and_sandwich_is_recorded():
    s = with_offsets(simulate(noise=0.2, seed=3))
    base = run(s, refant=0, kind="delay_and_offset")
    same = run(s, refant=0, kind="delay_and_offset", k_error="diagonal")
    assert np.array_equal(base.err, same.err)
    assert "k_error" not in base.settings
    new = run(s, refant=0, kind="delay_and_offset", k_error="sandwich")
    assert new.settings["k_error"] == "sandwich"
    assert np.array_equal(new.delays, base.delays)
    assert np.all(new.err[:, :, 0] == 0)  # the refant's referenced delay
    assert np.all(new.err[:, :, 1:] > 0)


def test_sandwich_is_refused_for_delay_and_unknown_values():
    s = simulate(nant=3, ntime=1, nchan=8)
    with pytest.raises(ValueError, match="delay_and_offset only"):
        run(s, kind="delay", k_error="sandwich")
    with pytest.raises(ValueError, match="k_error must be"):
        run(s, kind="delay_and_offset", k_error="full")
    assert cal_delay.K_ERRORS == ("diagonal", "sandwich")


def test_config_key():
    key = core_config.SCHEMA["calibrate"]["k_error"]
    assert key.default == "diagonal"
    assert key.choices == ("diagonal", "sandwich")
