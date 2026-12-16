# SPDX-License-Identifier: MIT
"""Issue #538: `split.average` skips the identity row pass and sums the
fallback means only where needed; every output bit matches the rule as it
was written before (kept here as the reference)."""

import numpy as np
import pytest
from rang import split


def reference(data, flag, weight, row_starts, chan_starts):
    good = ~flag
    w_good = np.where(good, weight, 0.0)

    def red(a):
        a = np.add.reduceat(a, row_starts, axis=0)
        return np.add.reduceat(a, chan_starts, axis=1)

    n_good = red(good.astype(np.int64))
    sw_good = red(w_good)
    sw_all = red(weight)
    swd_good = red(w_good * data)
    swd_all = red(weight * data)
    count_all = red(np.ones(flag.shape, np.int64))
    sd_good = red(np.where(good, data, 0))
    sd_all = red(data)
    any_good = n_good > 0
    with np.errstate(invalid="ignore", divide="ignore"):
        mean_good = np.where(sw_good > 0, swd_good / sw_good, sd_good / n_good)
        mean_all = np.where(sw_all > 0, swd_all / sw_all, sd_all / count_all)
    out = np.where(any_good, mean_good, mean_all)
    wout = np.where(any_good, sw_good, sw_all)
    return out, ~any_good, wout


def _case(rng):
    n = int(rng.integers(1, 200))
    nc = int(rng.integers(1, 30))
    npol = int(rng.choice([1, 2, 4]))
    shape = (n, nc, npol)
    scale = 10.0 ** rng.integers(-6, 6, shape)
    d = (rng.standard_normal(shape) + 1j * rng.standard_normal(shape)) * scale
    d[rng.random(shape) < 0.02] = -0.0
    d[rng.random(shape) < 0.005] = np.nan
    f = rng.random(shape) < rng.choice([0.0, 0.1, 0.5, 0.95, 1.0])
    w = rng.random(shape) * 10.0 ** rng.integers(-3, 3, shape)
    w[rng.random(shape) < rng.choice([0.0, 0.05, 0.5, 1.0])] = 0.0
    if rng.random() < 0.3:
        f[: n // 2] = True
    if rng.random() < 0.3:
        w[:, : nc // 3] = 0.0
    kind = int(rng.integers(3))
    if kind == 0:
        rs = np.arange(n)
    elif kind == 1:
        rs = np.arange(0, n, int(rng.integers(1, 150)))
    else:
        rs = np.unique(np.r_[0, rng.integers(0, n, int(rng.integers(0, n)))])
    cs = np.arange(0, nc, int(rng.integers(1, 20)))
    return d, f, w, rs, cs


@pytest.mark.parametrize("seed", range(4))
def test_average_bit_identical(seed):
    rng = np.random.default_rng(538 + seed)
    for _ in range(40):
        d, f, w, rs, cs = _case(rng)
        for x, y in zip(reference(d, f, w, rs, cs), split.average(d, f, w, rs, cs)):
            assert x.dtype == y.dtype
            assert x.shape == y.shape
            assert x.tobytes() == y.tobytes()


def test_bin_rows():
    sel, starts = split._bin_rows(np.array([0, 3, 4, 8]), 10, np.array([1, 3]))
    assert sel.tolist() == [3, 8, 9]
    assert starts.tolist() == [0, 1]
