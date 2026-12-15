# SPDX-License-Identifier: MIT
"""Issue #418 (research/df-exact-418.md): Df key `exact` (Dflls only) solves
the leakages against the full Jones product D_p M D_q^H by fixed-point
steps from the linear answer. The note's gates are
research/results/df-exact-418/gates.py; these tests keep their shape."""

import copy

import numpy as np
import pytest
from rang import cal_pol, core_config, core_ms_write, core_pipeline
from test_polcal_strategies_97 import STRATEGY, _array, _jones, _loaded, _problems

pytest.importorskip("rang._core")


def _data(dmag, q, u, nant=10, nchan=2, seed=418):
    rng = np.random.default_rng(seed)
    a1, a2, t, pa = _array(nant, ntime=16)
    nrow = len(a1)
    m = np.array([1 + q, u, u, 1 - q], complex)
    model = cal_pol.rotate(np.broadcast_to(m, (nrow, nchan, 4)).copy(), pa, pa)
    d = dmag * np.exp(1j * rng.uniform(-np.pi, np.pi, (nant, nchan, 2)))
    mm = model.reshape(nrow, nchan, 2, 2)
    data = _jones(d[a1]) @ mm @ np.conj(np.swapaxes(_jones(d[a2]), -1, -2))
    return _loaded(data.reshape(nrow, nchan, 4), model, a1, a2, 8.0 * t, pa,
                   nant, nchan), d  # fmt: skip


def _solve(ld, refant, exact):
    sol = cal_pol.df_solve(ld, refant=refant, minsnr=0.0, minblperant=1, exact=exact)
    return np.transpose(sol.d[0], (1, 0, 2))


def test_exact_recovers_large_leakages_on_a_polarised_calibrator():
    ld, d = _data(0.08, 0.05, 0.08)
    linear = np.abs(_solve(ld, None, 0) - d).max()
    exact = np.abs(_solve(ld, None, cal_pol.EXACT_ITERATIONS) - d).max()
    assert linear > 1e-5  # the neglected bilinear term
    assert exact < 1e-8


def test_exact_changes_nothing_on_an_unpolarised_calibrator():
    ld, _ = _data(0.08, 0.0, 0.0)
    assert np.array_equal(_solve(ld, 0, 0), _solve(ld, 0, cal_pol.EXACT_ITERATIONS))


def test_exact_needs_dflls(tmp_path):
    with pytest.raises(ValueError, match="needs poltype Dflls"):
        cal_pol.df("unit.ms", field_id=0, exact=True)
    raw = copy.deepcopy(STRATEGY)
    raw["calibrate"]["polcal"]["terms"][3]["exact"] = True
    assert _problems(raw) == set()
    raw["calibrate"]["polcal"]["terms"][3]["poltype"] = "Df"
    raw["calibrate"]["polcal"]["terms"][3].pop("reference")
    assert "calibrate.polcal.terms[3].exact" in _problems(raw)


def test_exact_absent_keeps_the_hash_and_reaches_the_term(tmp_path):
    from test_c6w_polwire import _with_feed
    from test_w2_commands import make_ms

    if not core_ms_write.has_creator():
        pytest.skip("extension built without the table writer")
    base = core_config.validate(STRATEGY, ["calibrate"])
    term = base["calibrate"]["polcal"]["terms"][3]
    assert "exact" not in term  # absent: the stage hash is as before
    raw = copy.deepcopy(STRATEGY)
    raw["calibrate"]["polcal"]["terms"][3]["exact"] = True
    config = core_config.validate(raw, ["calibrate"])
    ms = _with_feed(make_ms(tmp_path / "x.ms"))
    terms = core_pipeline.chain_terms(
        config, core_pipeline.inspect_ms(ms), tmp_path / "c.yaml"
    )
    dl = next(t for t in terms if t.get("name") == "Dl")
    assert dl["exact"] is True
