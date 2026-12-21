# SPDX-License-Identifier: MIT
"""Issue #593: selfcal and refant argument checks."""

import numpy as np
import pytest
from snel import cal_refant, cal_selfcal


@pytest.mark.parametrize("freqint", [True, False, 2.5, "x", -1])
def test_freq_bins_refuses_bool_fraction_and_garbage(freqint):
    with pytest.raises(ValueError, match="freqint"):
        cal_selfcal.freq_bins(np.linspace(1e9, 2e9, 8), freqint)


def test_freq_bins_takes_whole_floats():
    fb, _ = cal_selfcal.freq_bins(np.linspace(1e9, 2e9, 8), 2.0)
    assert fb.tolist() == [0, 0, 1, 1, 2, 2, 3, 3]


@pytest.mark.parametrize("clip", [(2.0, 0.5), (np.nan, 2.0), (0.5, np.inf), (1.0,)])
def test_gain_clip_refuses_reversed_or_non_finite(clip):
    with pytest.raises(ValueError, match="gain_clip"):
        cal_selfcal._clip(np.ones(4, complex), np.zeros(4, bool), clip)


def test_gain_clip_unchanged_for_good_bounds():
    g = np.array([0.4, 1.0, 2.1, np.nan], complex)
    flags, n = cal_selfcal._clip(g, np.zeros(4, bool), (0.5, 2.0))
    assert flags.tolist() == [True, False, True, True] and n == 3


@pytest.mark.parametrize(
    ("refant", "match"),
    [(True, "name or index"), ([0], "name or index"), ("m009", "not an antenna"),
     (5, "out of range"), (1.0, "name or index")],
)  # fmt: skip
def test_refant_index_refuses_bad_values(refant, match):
    with pytest.raises(ValueError, match=match):
        cal_selfcal._refant_index(refant, ["m000", "m001"])


def test_refant_index_takes_names_and_indices():
    assert cal_selfcal._refant_index("m001", ["m000", "m001"]) == 1
    assert cal_selfcal._refant_index(np.int64(0), ["m000", "m001"]) == 0


def test_caracal_refant_on_an_empty_antenna_table(tmp_path, monkeypatch):
    class _T:
        nrows = 0

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def getcol(self, name):
            return np.zeros((0, 3)) if name == "POSITION" else []

    monkeypatch.setattr(cal_refant.core_ms, "open_table", lambda p: _T())
    with pytest.raises(cal_refant.NoReferenceAntenna, match="no rows in ANTENNA"):
        cal_refant.caracal_refant(tmp_path / "x.ms")
