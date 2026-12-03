# SPDX-License-Identifier: MIT
"""The facet DD convention (python/rang/dd_facets.py; owner decision
2026-11-28, research/dd15-beam-gate.md section 12) on small synthetic inputs."""

import importlib.util
from pathlib import Path

import numpy as np
import pytest
from rang import dd_facets

ROOT = Path(__file__).resolve().parents[1]
# DD4's d1-d3 (research/results/dd4-eso137/catalogue-selection.json): rho in
# degrees and the catalogue's S_app / S_1043, the nominal beam at 1043.15 MHz.
RHO = np.array([0.24796718959690875, 0.38311741773764996, 0.8259693255882521])
S_RATIO = np.array(
    [0.9649812979819967 / 1.0517264012594822,
     0.09822119303827005 / 0.12083226837706304,
     0.08250694340041168 / 0.22876975838315972]
)  # fmt: skip
BNOM = np.array([1.0, 0.91752123, 0.81287221, 0.36065494])


def _gains(seed=5, ndir=4):
    rng = np.random.default_rng(seed)
    shape = (4, 1, 3, ndir, 2)
    g = np.exp(0.1 * rng.normal(size=shape)) * np.exp(1j * rng.normal(size=shape))
    g[:, 0, 1, 2, 0] *= 10.0  # amplitude above 3: untrusted
    g[1, 0, 0, ndir - 1, 1] *= 0.1  # below 1/3
    f = np.zeros(shape[:-1], np.int8)
    f[2, 0, 2, 1] = 1  # flagged
    return g, f


def test_mauch_beam_matches_the_catalogue():
    b = dd_facets.mauch_power_beam(RHO, 1043.15e6)
    np.testing.assert_allclose(b, S_RATIO, rtol=1e-12)
    np.testing.assert_allclose(b, BNOM[1:], atol=5e-9)
    assert dd_facets.mauch_power_beam(0.0, 1.4e9) == 1.0
    # the removable singularity at 1.189 x = 1/2
    x0 = 0.5 / 1.189 * 57.5 / 60.0
    assert float(dd_facets.mauch_power_beam(x0, 1.5e9)) == pytest.approx(
        (np.pi / 4) ** 2
    )


def test_partition_and_d0():
    assert dd_facets.high_beam(BNOM).tolist() == [True, True, True, False]
    assert dd_facets.high_beam([0.2, 0.6, 0.4]).tolist() == [True, True, False]
    assert dd_facets.high_beam(BNOM, threshold=0.0).all()


def test_untrusted():
    g, f = _gains()
    bad = dd_facets.untrusted(g, f)
    assert bad[0, 0, 1, 2] and bad[1, 0, 0, 3] and bad[2, 0, 2, 1]
    assert int(bad.sum()) == 4 + 1 + 1


def test_rule_q():
    g, f = _gains()
    bad = dd_facets.untrusted(g, f)
    for cyc in (0, 1):
        ig, b = dd_facets.pinned_image_gains(g, f, cyc)
        np.testing.assert_array_equal(b, bad)
        np.testing.assert_allclose(np.abs(ig), 1.0, rtol=1e-15)
        ok = ~bad[..., None].repeat(2, -1)
        np.testing.assert_array_equal(ig[ok], (g / np.abs(g))[ok])
    ig, _ = dd_facets.pinned_image_gains(g, f, 2)
    np.testing.assert_array_equal(ig[~bad], g[~bad])
    assert (ig[bad] == 1.0).all()


def test_rule_q_equals_the_dd13_driver():
    spec = importlib.util.spec_from_file_location(
        "dd13", ROOT / "tools" / "oracles" / "dd13" / "dd13.py"
    )
    dd13 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dd13)
    g, f = _gains(seed=9)
    for cyc in (0, 1, 2, 5, 99):
        mine, b1 = dd_facets.pinned_image_gains(g, f, cyc)
        theirs, b2 = dd13.image_gains("Q", g, f, None, cyc)
        np.testing.assert_array_equal(mine, theirs)
        np.testing.assert_array_equal(b1, b2)


def test_report_keeps_every_direction():
    plan = dd_facets.LowBeamPlan(BNOM)
    assert plan.policy == "report" and plan.low == [3] and plan.solved == [0, 1, 2, 3]
    models = np.arange(2 * 3 * 4 * 4, dtype=np.complex64).reshape(2, 3, 4, 4)
    assert plan.solve_models(models) is models
    g, f = _gains()
    g2, f2 = plan.full_gains(g, f)
    assert g2 is g and f2 is f
    lab = plan.flux_labels()
    assert lab["d1"] == lab["d2"] == lab["d0"] == "calibrated"
    assert lab["d3"].startswith("uncalibrated: B_nom 0.361 < 0.5")


def test_exclude_merges_into_d0():
    plan = dd_facets.LowBeamPlan(BNOM, policy="exclude")
    assert plan.solved == [0, 1, 2] and plan.low == [3]
    rng = np.random.default_rng(1)
    models = (
        rng.normal(size=(5, 2, 4, 4)) + 1j * rng.normal(size=(5, 2, 4, 4))
    ).astype(np.complex64)
    m = plan.solve_models(models)
    assert m.shape == (5, 2, 3, 4)
    np.testing.assert_array_equal(m[:, :, 0], models[:, :, 0] + models[:, :, 3])
    np.testing.assert_array_equal(m[:, :, 1:], models[:, :, 1:3])
    g, f = _gains(ndir=3)
    g4, f4 = plan.full_gains(g, f)
    assert g4.shape == g.shape[:-2] + (4, 2) and f4.shape == f.shape[:-1] + (4,)
    np.testing.assert_array_equal(g4[..., 3, :], g[..., 0, :])
    np.testing.assert_array_equal(g4[..., :3, :], g)
    np.testing.assert_array_equal(f4[..., 3], f[..., 0])
    # the predicted sum is unchanged by the merge when the gains are d0's
    assert "merged into d0" in plan.flux_labels()["d3"]
    rec = plan.record()
    assert rec["policy"] == "exclude" and rec["solved"] == [0, 1, 2]


def test_no_low_facet_is_identity_and_bad_policy():
    plan = dd_facets.LowBeamPlan([1.0, 0.9, 0.7], policy="exclude")
    models = np.zeros((1, 1, 3, 4), np.complex64)
    assert plan.solve_models(models) is models
    with pytest.raises(ValueError):
        dd_facets.LowBeamPlan(BNOM, policy="drop")
    with pytest.raises(ValueError):
        plan.solve_models(np.zeros((1, 1, 4, 4)))
