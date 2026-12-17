# SPDX-License-Identifier: MIT
"""Byte-identity and edge-shape tests for strip-tiled `sumthreshold` and
`smooth_clip` (`03-flag-speed`)."""

import numpy as np
import pytest
from rang import _core, core_flag


@pytest.mark.parametrize("nchan", [1, 15, 31, 32, 33, 65])
def test_flag_rows_strip_tiles_handle_unaligned_channel_counts_deterministically(nchan):
    rng = np.random.default_rng(5849 + nchan)
    ntime, ncorr = 24, 4
    pairs = [(0, 1), (0, 2), (1, 2)]
    nbl = len(pairs)
    nrow = ntime * nbl
    a1 = np.tile(np.array([p[0] for p in pairs], np.int32), ntime)
    a2 = np.tile(np.array([p[1] for p in pairs], np.int32), ntime)
    times = np.repeat(5.1e9 + 8.0 * np.arange(ntime, dtype=np.float64), nbl)
    ant_pos = np.array(
        [
            [5.1e6, 2.0e6, -3.2e6],
            [5.1e6 + 90.0, 2.0e6, -3.2e6],
            [5.1e6, 2.0e6 + 90.0, -3.2e6],
        ],
        np.float64,
    )
    chan_freq = np.linspace(900e6, 1600e6, nchan, dtype=np.float64)
    chan_width = np.full(nchan, 2e5, dtype=np.float64)
    corr_type = np.array([9, 10, 11, 12], dtype=np.int32)

    data = (
        1.0
        + 0.1 * rng.standard_normal((nrow, nchan, ncorr))
        + 0.1j * rng.standard_normal((nrow, nchan, ncorr))
    ).astype(np.complex64)
    data[::11, nchan // 2, :] += 15.0
    flags = np.zeros((nrow, nchan, ncorr), dtype=bool)
    flags[0, 0, :] = True

    strat = core_flag.parse_strategy(
        """
strategies:
  -
    name: uv
    task: uvcontsub_flagger
    kwargs:
      major_cycles: 3
      or_original_from_cycle: 1
      taylor_degrees: 2
      sigma: 3.0
  -
    name: st
    task: sum_threshold
    kwargs:
      outlier_nsigma: 3.5
      windows_time: [1, 2, 4]
      windows_freq: [1, 2]
      background_reject: 2.0
      background_iterations: 2
      num_major_iterations: 2
"""
    )
    r1 = core_flag.flag_rows(
        data,
        flags,
        a1,
        a2,
        times,
        ant_pos,
        chan_freq,
        chan_width,
        corr_type,
        strat,
        masks=[],
    )
    r2 = core_flag.flag_rows(
        data,
        flags,
        a1,
        a2,
        times,
        ant_pos,
        chan_freq,
        chan_width,
        corr_type,
        strat,
        masks=[],
    )
    assert np.array_equal(r1["flags"], r2["flags"])
    assert r1["flags"].any()


@pytest.mark.parametrize("replacement", [2.0, -1.0])
def test_smooth_clip_and_link_unaligned_cube_and_replacement_modes(replacement):
    rng = np.random.default_rng(5855)
    nz, ny, nx = 11, 19, 23
    cube = rng.standard_normal((nz, ny, nx), dtype=np.float32)
    cube[0, 0, :] = np.nan
    cube[4:8, 8:13, 10:15] += 9.0

    m1 = np.zeros_like(cube, dtype=np.uint8)
    k1 = _core.smooth_clip(
        cube,
        m1,
        nz,
        ny,
        nx,
        [0.0, 2.5, 4.0],
        [0, 3, 5],
        5.0,
        replacement,
        "mad",
        "negative",
        0,
        True,
    )
    assert m1[5, 10, 12] == 1
    assert np.isnan(cube[0, 0, :]).all()
    assert len(k1) == 9

    labels, nsrc = _core.smooth_clip_link(cube, m1, nz, ny, nx, (1, 1, 1), 3, 3, False)
    labels = labels.reshape(cube.shape)
    assert nsrc == 1
    assert labels[5, 10, 12] == 1
    assert (labels[m1 == 0] == 0).all()
