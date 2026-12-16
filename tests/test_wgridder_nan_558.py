# SPDX-License-Identifier: MIT
"""Issue #558: a NaN or Inf visibility whose weight or mask is 0 is not
gridded, so it no longer makes the whole dirty image NaN (ducc0 0.42.0
does: its activity test multiplies |vis|^2 by weight and mask). The image
is bit for bit the one with a finite value in that slot."""

import numpy as np
import pytest
from rang import core_wgridder

NROW, NCHAN, N = 200, 1, 64


def _case(seed=558, dtype=np.complex128):
    rng = np.random.default_rng(seed)
    uvw = rng.uniform(-500, 500, (NROW, 3))
    uvw[:, 2] *= 0.1
    vis = (rng.normal(size=(NROW, NCHAN)) + 1j * rng.normal(size=(NROW, NCHAN))).astype(
        dtype
    )
    real = np.float32 if dtype == np.complex64 else np.float64
    wgt = rng.uniform(0.5, 1.5, (NROW, NCHAN)).astype(real)
    return uvw, np.array([1.4e9]), vis, wgt


def _dirty(uvw, freq, vis, wgt=None, mask=None):
    return core_wgridder.vis2dirty(
        uvw=uvw,
        freq=freq,
        vis=vis,
        wgt=wgt,
        mask=mask,
        npix_x=N,
        npix_y=N,
        pixsize_x=1e-4,
        pixsize_y=1e-4,
        epsilon=1e-6,
    )


@pytest.mark.parametrize("dtype", [np.complex128, np.complex64])
@pytest.mark.parametrize("bad", [np.nan, np.inf])
def test_zero_weight_nan_is_not_gridded(dtype, bad):
    uvw, freq, vis, wgt = _case(dtype=dtype)
    wgt[17, 0] = 0
    want = _dirty(uvw, freq, vis, wgt)
    assert np.isfinite(want).all()
    vis[17, 0] = bad
    got = _dirty(uvw, freq, vis, wgt)
    assert got.tobytes() == want.tobytes()


@pytest.mark.parametrize("bad", [np.nan, -np.inf])
def test_masked_nan_is_not_gridded(bad):
    uvw, freq, vis, wgt = _case()
    mask = np.ones((NROW, NCHAN), np.uint8)
    mask[42, 0] = 0
    want = _dirty(uvw, freq, vis, wgt, mask)
    vis[42, 0] = complex(0.0, bad)
    got = _dirty(uvw, freq, vis, wgt, mask)
    assert got.tobytes() == want.tobytes()


def test_an_active_nan_still_spreads():
    uvw, freq, vis, wgt = _case()
    vis[3, 0] = np.nan
    assert np.isnan(_dirty(uvw, freq, vis, wgt)).all()
