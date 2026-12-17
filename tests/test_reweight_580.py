# SPDX-License-Identifier: GPL-3.0-or-later
"""Issue #580: unflagged non-finite visibilities in `reweight` and non-finite
`raw` block variances in `reweight.fill`."""

import numpy as np
import pytest
from rang import reweight


@pytest.mark.parametrize("statistic", ["classic", "mad", "clipped"])
def test_unflagged_nonfinite_cells_are_excluded_from_block_variances(statistic):
    rng = np.random.default_rng(580)
    v = (rng.normal(0.0, 2.0, (100, 4)) + 1j * rng.normal(0.0, 3.0, (100, 4))).astype(
        np.complex64
    )
    group = np.zeros(100, np.uint32)

    ok_ref = np.ones(v.shape, bool)
    ok_ref[:15, 0] = False
    want_var, want_count = reweight.block_variances(
        v, ok_ref, group, 1, 4, statistic, 1
    )

    corrupted = v.copy()
    corrupted[:5, 0] = np.complex64(complex(np.nan, 0.0))
    corrupted[5:10, 0] = np.complex64(complex(1.0, np.nan))
    corrupted[10:15, 0] = np.complex64(complex(np.inf, -np.inf))
    got_var, got_count = reweight.block_variances(
        corrupted, np.ones(v.shape, bool), group, 1, 4, statistic, 1
    )

    assert np.array_equal(got_count, want_count)
    assert got_var.tobytes() == want_var.tobytes()


def test_all_nonfinite_unflagged_block_yields_zero_count_and_nan():
    v = np.full((8, 4), np.complex64(complex(np.nan, np.nan)))
    group = np.zeros(8, np.uint32)
    var, count = reweight.block_variances(
        v, np.ones(v.shape, bool), group, 1, 4, "mad", 1
    )
    assert count[0, 0] == 0
    assert np.isnan(var[0, 0])


def test_fill_excludes_nonfinite_raw_blocks_from_pooled_counts():
    keys = np.array(
        [
            [0, 1, 0, 0, 1],
            [0, 1, 0, 0, 2],
            [0, 2, 0, 0, 1],
            [0, 2, 0, 0, 2],
        ],
        dtype=np.int64,
    )
    # Scan 1 baseline 0-1 has non-finite raw with count 100; scan 2 has raw 4.0
    # with count 300 (>= minsamp 200). Pooling must give 4.0, not 300*4 / 400 = 3.0.
    raw = np.array([[np.nan], [9.0], [4.0], [9.0]])
    count = np.array([[100], [300], [300], [300]])
    var = np.where((count >= 200) & np.isfinite(raw), raw, np.nan)
    out, filled = reweight.fill(var, keys, raw, count, 200)
    assert out[0, 0] == pytest.approx(4.0, rel=1e-12)
    assert filled == {"pooled": 1, "array": 0}

    # When finite counts sum to 120 (< minsamp 200), non-finite count 120 must
    # not push csum to 240; both holes fall back to the array median (9.0).
    raw2 = np.array([[np.inf], [9.0], [4.0], [9.0]])
    count2 = np.array([[120], [300], [120], [300]])
    var2 = np.where((count2 >= 200) & np.isfinite(raw2), raw2, np.nan)
    out2, filled2 = reweight.fill(var2, keys, raw2, count2, 200)
    assert out2[0, 0] == pytest.approx(9.0, rel=1e-12)
    assert out2[2, 0] == pytest.approx(9.0, rel=1e-12)
    assert filled2 == {"pooled": 0, "array": 2}
