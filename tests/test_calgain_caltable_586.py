# SPDX-License-Identifier: MIT
"""Issue #586: `cal_gain.parse_solint` rejects `bool`, `None`, `NaN`, and
numeric/unit-suffixed `Inf` durations (preventing `INT64_MIN` interval collapse
in `solint_bins`), and `formats.caltable.CalTable` handles 0-row calibration
tables cleanly in `params`, `flags`, `snr`, and `summary()`."""

import warnings

import numpy as np
import pytest
from snel import cal_gain
from snel.formats import caltable


@pytest.mark.parametrize(
    "bad",
    [
        True,
        False,
        None,
        0,
        -5,
        0.0,
        -0.5,
        float("nan"),
        float("inf"),
        float("-inf"),
        "nan",
        "NaN",
        "nan s",
        "nan min",
        "inf s",
        "inf min",
        "inf h",
        "+inf",
        "-inf",
        "0s",
        "-10s",
    ],
)
def test_parse_solint_rejects_bool_none_nonpositive_nan_and_numeric_inf(bad):
    with pytest.raises(ValueError):
        cal_gain.parse_solint(bad)
    with pytest.raises(ValueError):
        cal_gain.solint_bins(
            np.array([0.0, 8.0, 16.0]),
            np.array([1, 1, 1]),
            np.array([0, 0, 0]),
            solint=bad,
        )


def test_parse_solint_accepts_valid_strings_and_positive_numbers():
    assert cal_gain.parse_solint("inf") == "inf"
    assert cal_gain.parse_solint("INF") == "inf"
    assert cal_gain.parse_solint("int") == "int"
    assert cal_gain.parse_solint("INT") == "int"
    assert cal_gain.parse_solint(60) == 60.0
    assert cal_gain.parse_solint(np.float64(15.5)) == 15.5
    assert cal_gain.parse_solint("30s") == 30.0
    assert cal_gain.parse_solint("2min") == 120.0
    assert cal_gain.parse_solint("0.5h") == 1800.0


def test_empty_caltable_params_flags_snr_summary_and_roundtrip(tmp_path):
    sub = {
        "ANTENNA": {"NAME": ["m000", "m001"]},
        "FIELD": {"NAME": ["CAL"], "PHASE_DIR": [np.zeros((1, 2))]},
        "SPECTRAL_WINDOW": {
            "NAME": ["spw0"],
            "NUM_CHAN": [np.int32(4)],
            "CHAN_FREQ": [np.linspace(1.3e9, 1.5e9, 4)],
            "CHAN_WIDTH": [np.full(4, 5e7)],
            "EFFECTIVE_BW": [np.full(4, 5e7)],
            "RESOLUTION": [np.full(4, 5e7)],
            "TOTAL_BANDWIDTH": [2e8],
            "REF_FREQUENCY": [1.3e9],
            "MEAS_FREQ_REF": [np.int32(5)],
            "NET_SIDEBAND": [np.int32(1)],
            "IF_CONV_CHAIN": [np.int32(0)],
            "FREQ_GROUP": [np.int32(0)],
            "FREQ_GROUP_NAME": [""],
            "FLAG_ROW": [False],
        },
        "OBSERVATION": {"TELESCOPE_NAME": ["MeerKAT"]},
    }
    empty_b = caltable.from_gains(
        "B",
        [],
        [0, 1],
        np.zeros((0, 2, 4, 2), dtype=np.complex64),
        subtables=sub,
    )
    assert empty_b.nrows == 0
    assert empty_b.params.shape == (0, 4, 2)
    assert empty_b.params.dtype == np.complex64
    assert empty_b.flags.shape == (0, 4, 2)
    assert empty_b.flags.dtype == np.dtype(bool)
    assert empty_b.snr.shape == (0, 4, 2)
    assert empty_b.snr.dtype == np.float32
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        s = empty_b.summary()
    assert s == {
        "vis_cal": "B Jones",
        "rows": 0,
        "antennas": [],
        "reference_antenna": [],
        "times": 0,
        "spws": [],
        "param_shape": [4, 2],
        "par_type": "Complex",
        "flagged_fraction": 0.0,
    }

    empty_k = caltable.from_gains(
        "K",
        [],
        [0, 1],
        np.zeros((0, 2, 1, 2), dtype=np.float32),
        subtables={
            **sub,
            "SPECTRAL_WINDOW": {
                **sub["SPECTRAL_WINDOW"],
                "CHAN_FREQ": [np.array([1.4e9])],
                "NUM_CHAN": [np.int32(1)],
            },
        },
    )
    assert empty_k.params.shape == (0, 1, 2)
    assert empty_k.params.dtype == np.float32
    assert empty_k.summary()["flagged_fraction"] == 0.0

    # Writing and reading back an empty caltable also preserves 0-row summary/params.
    out = tmp_path / "empty.B"
    caltable.write(empty_b, out)
    back = caltable.read(out)
    assert back.nrows == 0
    assert back.params.shape == (0, 4, 2)
    assert back.summary()["rows"] == 0
    assert back.summary()["flagged_fraction"] == 0.0
