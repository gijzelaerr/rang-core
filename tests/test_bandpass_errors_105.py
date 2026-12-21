# SPDX-License-Identifier: MIT
"""Issue #105 (audit row 19): odd shapes give named errors, not numpy's or a
kernel assertion's."""

import numpy as np
import pytest
from snel import cal_bandpass, cal_selfcal, core


def test_freq_bins_of_no_channels_names_the_problem():
    with pytest.raises(ValueError, match="no channels selected"):
        cal_selfcal.freq_bins([], "inf")


@pytest.mark.parametrize("freqint", ["8MHz", "x", [2]])
def test_freq_bins_refuses_a_freqint_that_is_not_channels(freqint):
    with pytest.raises(ValueError, match="whole number of channels"):
        cal_selfcal.freq_bins(np.linspace(1e9, 1.1e9, 8), freqint)


def test_freq_bins_keeps_its_bins():
    fb, freq = cal_selfcal.freq_bins(np.arange(8.0), 3)
    assert fb.tolist() == [0, 0, 0, 1, 1, 1, 2, 2]
    assert freq.tolist() == [1.0, 4.0, 6.5]


def test_fill_gaps_names_shape_errors():
    gains = np.ones((2, 5, 3, 2), np.complex64)
    flags = np.zeros((2, 5, 3, 2), bool)
    with pytest.raises(ValueError, match=r"\(time, channel, antenna, hand\)"):
        cal_bandpass.fill_gaps(gains[0], flags[0], 2)
    with pytest.raises(ValueError, match="flags have shape"):
        cal_bandpass.fill_gaps(gains, flags[:, :4], 2)
    with pytest.raises(ValueError, match="fillgaps must be"):
        cal_bandpass.fill_gaps(gains, flags, -1)
    with pytest.raises(ValueError, match="fillgaps must be"):
        cal_bandpass.fill_gaps(gains, flags, 1.5)


def test_the_kernel_refuses_wrong_sizes_with_a_value_error():
    ext = core.extension()
    sol = np.zeros(2 * 6, np.float32)
    flag = np.zeros(6, np.uint8)
    ext.cal_bandpass_fill_gaps(1, 3, 2, 2, sol, flag)
    with pytest.raises(ValueError):
        ext.cal_bandpass_fill_gaps(1, 4, 2, 2, sol, flag)
