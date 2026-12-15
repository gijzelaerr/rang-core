# SPDX-License-Identifier: MIT
"""The `antenna_outliers` strategy task (issue #186, research/antenna-outliers-186.md): encoded,
checked, and through `flag_rows` it flags one antenna's baselines where they stand out."""

import numpy as np
import pytest
from rang import core_flag


def test_encoded_with_defaults_and_checked():
    row = core_flag.encode_steps([{"task": "antenna_outliers", "kwargs": {}}])[0]
    assert list(row[:4]) == [7, 5.0, 3, 0]
    row = core_flag.encode_steps(
        [{"task": "antenna_outliers", "kwargs": {"nsigma": 4, "freq_extend": 2}}]
    )[0]
    assert list(row[:4]) == [7, 4, 3, 2]
    for bad in ({"nsigma": 0}, {"min_baselines": 0}, {"freq_extend": -1}, {"x": 1}):
        with pytest.raises(ValueError):
            core_flag.encode_steps([{"task": "antenna_outliers", "kwargs": bad}])


def test_flags_the_antenna_band_through_flag_rows():
    pytest.importorskip("rang._core")
    nant, ntime, nchan = 10, 16, 32
    i, j = np.triu_indices(nant, 1)
    nbl = len(i)
    rng = np.random.default_rng(186)
    shape = (ntime * nbl, nchan, 4)
    data = (rng.standard_normal(shape) + 1j * rng.standard_normal(shape)).astype(
        np.complex64
    )
    ant1 = np.tile(i, ntime)
    ant2 = np.tile(j, ntime)
    on = (ant1 == 4) | (ant2 == 4)
    data[np.ix_(on, np.arange(8, 14), [0])] *= 8
    pos = np.zeros((nant, 3))
    pos[:, 0] = np.arange(nant) * 100.0
    out = core_flag.flag_rows(
        data, np.zeros(shape, bool), ant1, ant2, np.repeat(np.arange(ntime, dtype=float), nbl),
        pos, np.linspace(1.3e9, 1.4e9, nchan), np.full(nchan, 1e5), np.array([9, 10, 11, 12]),
        [{"task": "antenna_outliers", "kwargs": {}}], masks=[],
    )  # fmt: skip
    flags = out["flags"][:, :, 0]
    assert flags[on][:, 8:14].all()
    assert not flags[on][:, :8].any() and not flags[on][:, 14:].any()
    assert not flags[~on].any()
