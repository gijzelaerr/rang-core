# SPDX-License-Identifier: GPL-3.0-or-later
"""Bit-identity tests for `reweight` fast paths (`02-reweight-speed`)."""

import numpy as np
from rang import reweight


def _reference_regularise(var, smooth):
    if not smooth:
        return var
    out = var.copy()
    n = var.shape[1]
    half = int(smooth) // 2
    for g in range(var.shape[0]):
        row = var[g]
        if not np.isfinite(row).any():
            continue
        sm = np.array(
            [
                reweight._nanmedian(row[max(0, i - half) : i + half + 1])
                for i in range(n)
            ]
        )
        sm = np.where(np.isfinite(sm), sm, np.nanmedian(row))
        out[g] = np.where(np.isfinite(row), row, sm)
    return out


def test_regularise_fast_path_is_bit_identical_to_reference():
    rng = np.random.default_rng(2026)
    var = rng.uniform(0.2, 5.0, (120, 33)).astype(np.float64)
    var[5, [0, 1, 16, 32]] = np.nan
    var[17, 4:15] = np.nan  # wider than smooth=5, hits row fallback median
    var[42, :] = np.nan
    for smooth in (0, 1, 3, 5, 7):
        got = reweight.regularise(var, smooth)
        want = _reference_regularise(var, smooth)
        assert got.tobytes() == want.tobytes()


def test_unique_int_rows_matches_numpy_unique_axis0_including_wide_spans():
    rng = np.random.default_rng(2027)
    cols = [rng.integers(-5, 40, size=500, dtype=np.int64) for _ in range(4)]
    got_u, got_inv = reweight._unique_int_rows(cols)
    want_u, want_inv = np.unique(np.stack(cols, axis=1), axis=0, return_inverse=True)
    assert np.array_equal(got_u, want_u)
    assert np.array_equal(got_inv, want_inv.reshape(-1))

    # Fallback path when product of spans exceeds 2^62.
    wide = [np.array([0, 1 << 20], np.int64) for _ in range(4)]
    got_u2, got_inv2 = reweight._unique_int_rows(wide)
    want_u2, want_inv2 = np.unique(np.stack(wide, axis=1), axis=0, return_inverse=True)
    assert np.array_equal(got_u2, want_u2)
    assert np.array_equal(got_inv2, want_inv2.reshape(-1))
