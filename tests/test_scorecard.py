# SPDX-License-Identifier: MIT
"""tools/scorecard.py (research/eval-ladder.md): the truth image, the flag
measures and the verdict rule, without running a stage."""

import importlib.util
import math
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "scorecard", ROOT / "tools" / "scorecard.py"
)
scorecard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scorecard)

CDELT = (-1.5 / 3600.0, 1.5 / 3600.0)


class FlatWcs:
    """Pixels from degrees on a flat sky, x towards the west."""

    def __init__(self, x0, y0):
        self.x0, self.y0 = x0, y0

    def world_to_pixel_values(self, ra, dec):
        return self.x0 + ra / CDELT[0], self.y0 + dec / CDELT[1]


def component(ra=0.0, dec=0.0, fwhm=0.0, flux=1.0, kind="point"):
    return {
        "kind": kind,
        "ra_deg": ra,
        "dec_deg": dec,
        "l": math.radians(ra),
        "m": math.radians(dec),
        "fwhm_arcsec": fwhm,
        "flux": flux,
        "alpha": -0.7,
        "ref_freq_hz": 1.284e9,
    }


def test_a_point_at_a_pixel_centre_peaks_at_its_flux():
    cov = scorecard.beam_covariance(8 / 3600, 6 / 3600, 30.0)
    image = scorecard.truth_image(
        (64, 64), FlatWcs(32, 32), CDELT, cov, [component()], [0.25]
    )
    assert image[32, 32] == pytest.approx(0.25)
    assert image.argmax() == 32 * 64 + 32


def test_a_gaussian_keeps_its_flux_and_lowers_its_peak():
    bmaj, bmin = 8 / 3600, 6 / 3600
    cov = scorecard.beam_covariance(bmaj, bmin, 0.0)
    image = scorecard.truth_image(
        (256, 256), FlatWcs(128, 128), CDELT, cov, [component(fwhm=20.0)], [1.0]
    )
    peak = math.sqrt(64 * 36 / ((64 + 400) * (36 + 400)))
    assert image[128, 128] == pytest.approx(peak)
    beam_area = math.pi * bmaj * bmin / (4 * math.log(2)) / abs(CDELT[0] * CDELT[1])
    assert image.sum() / beam_area == pytest.approx(1.0, rel=1e-6)


def test_the_position_angle_runs_from_north_through_east():
    cov = scorecard.beam_covariance(12 / 3600, 4 / 3600, 45.0)
    image = scorecard.truth_image(
        (64, 64), FlatWcs(32, 32), CDELT, cov, [component()], [1.0]
    )
    # East is towards lower x: the major axis runs north-east, (y+, x-).
    assert image[35, 29] > 10 * image[35, 35]


def test_effective_flux_is_the_weighted_channel_mean():
    freq = np.array([1.0e9, 1.284e9, 1.6e9])
    c = component(flux=2.0)
    assert scorecard.effective_flux(c, freq, [0, 1, 0]) == pytest.approx(2.0)
    both = scorecard.effective_flux(c, freq, [1, 0, 1])
    expect = (2.0 * (1.0 / 1.284) ** -0.7 + 2.0 * (1.6 / 1.284) ** -0.7) / 2
    assert both == pytest.approx(expect)


def test_points_near_a_gaussian_are_left_out():
    comps = [
        component(),
        component(ra=100 / 3600),
        component(ra=30 / 3600, fwhm=40.0, kind="gaussian"),
    ]
    assert scorecard.clear_points(comps) == [1]


def test_flag_measures():
    above5 = np.array([[1, 1, 0, 0]], dtype=bool)
    any_rfi = np.array([[1, 1, 1, 0]], dtype=bool)
    flagged = np.array([[1, 0, 0, 1]], dtype=bool)
    m = scorecard.flag_measures(flagged, above5, any_rfi)
    assert m["R5"] == 0.5 and m["FPR"] == 1.0 and m["precision_any"] == 0.5


@pytest.mark.parametrize(
    ("differences", "sign", "expect"),
    [
        ([0.03, 0.04, 0.05, 0.03], +1, "worse"),
        ([0.03, 0.04, -0.01, 0.03], +1, "no change"),  # one seed disagrees
        ([0.001, 0.002, 0.001, 0.001], +1, "no change"),  # inside the tolerance
        ([-0.03, -0.04, -0.05, -0.03], +1, "better"),
        ([-0.03, -0.04, -0.05, -0.03], -1, "worse"),  # recall: lower is worse
        ([], +1, "no change"),
    ],
)
def test_verdict(differences, sign, expect):
    assert scorecard.verdict(differences, sign, 0.02) == expect


def test_a_failed_run_kills_the_arm():
    base = {1: {"E": 1.0, "B": 0.01}, 2: {"E": 1.0, "B": 0.01}}
    arm = {1: {"E": 1.0, "B": 0.01}, 2: {"failed": "image exited 1"}}
    reading = scorecard.read_arm("image", arm, base)
    assert reading["killed"] and reading["reading"] == "worse"


def test_relative_and_absolute_differences():
    base = {s: {"E": 2.0, "B": 0.010} for s in (1, 2, 3, 4)}
    arm = {s: {"E": 2.1, "B": 0.012} for s in (1, 2, 3, 4)}
    reading = scorecard.read_arm("image", arm, base)
    assert reading["measures"]["E"]["mean"] == pytest.approx(0.05)
    assert reading["measures"]["E"]["verdict"] == "worse"
    assert reading["measures"]["B"]["verdict"] == "no change"
    assert reading["killed"]


def test_every_arm_names_a_known_base_and_stage():
    for name, arm in scorecard.ARMS.items():
        assert arm["stage"] in scorecard.MEASURES, name
        bases = (None, "control", scorecard.IMAGE_BASE, *scorecard.ARMS)
        assert arm["base"] in bases, name
