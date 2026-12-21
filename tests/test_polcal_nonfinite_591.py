# SPDX-License-Identifier: MIT
"""Issue #591: the crosshand (KCROSS, Xf) and leakage (Df) kernels have no
non-finite guard of their own; `cal_pol._flat` flags and zeroes non-finite
data, model and weight cells before every kernel call (#507). Pinned here:
through `cal_pol`, a NaN or Inf cell gives the result of flagging it."""

import numpy as np
import pytest
from snel import cal_pol
from test_cal_pol import RNG, _array, _loaded, _polarised_model

pytest.importorskip("snel._core")

BAD = ((3, 10, 1, np.nan), (5, 0, 2, np.inf), (7, 20, 1, complex(np.nan, 0.0)))


def _cases(data, model, weights, flag):
    """(data with non-finite cells, flagged copy) and the same for the
    model and the weights."""
    for where in ("data", "model", "weights"):
        d, m, w = data.copy(), model.copy(), weights.copy()
        f = flag.copy()
        for r, c, k, v in BAD:
            {"data": d, "model": m, "weights": w}[where][r, c, k] = (
                v.real if where == "weights" else v
            )
            f[r, c, k] = True
        d2, m2, w2 = data.copy(), model.copy(), weights.copy()
        for r, c, k, _v in BAD:
            d2[r, c, k] = 0
            m2[r, c, k] = 0
            w2[r, c, k] = 0
        yield where, (d, m, w, flag), (d2, m2, w2, f)


def _setup():
    nant, ntime, nchan = 6, 4, 32
    a1, a2, t = _array(nant, ntime)
    freq = 856e6 + 856e6 * (np.arange(nchan) + 0.5) / nchan
    angle = np.linspace(-1.0, 1.2, ntime)[t]
    model = _polarised_model(len(a1), nchan, angle).astype(np.complex64)
    x = np.exp(1j * 0.6)
    data = model.copy()
    data[..., 1] *= x
    data[..., 2] *= np.conj(x)
    data += 0.01 * (RNG.normal(size=data.shape) + 1j * RNG.normal(size=data.shape))
    weights = np.ones(data.shape, np.float32)
    flag = np.zeros(data.shape, bool)
    return a1, a2, freq, nant, data, model, weights, flag


@pytest.mark.parametrize("solver", ["kcross", "xf", "df"])
def test_a_non_finite_cell_equals_flagging_it(solver):
    a1, a2, freq, nant, data, model, weights, flag = _setup()
    tb = np.zeros(len(a1), np.int64)
    fn = {
        "kcross": cal_pol.kcross_solve,
        "xf": cal_pol.xf_solve,
        "df": lambda ld: cal_pol.df_solve(ld, refant=0),
    }[solver]
    for where, bad, flagged in _cases(data, model, weights, flag):
        d, m, w, f = bad
        got = fn(_loaded(d, m, a1, a2, tb, freq, nant, weights=w, flag=f))
        d, m, w, f = flagged
        want = fn(_loaded(d, m, a1, a2, tb, freq, nant, weights=w, flag=f))
        compared = 0
        for name in vars(want):
            a, b = getattr(got, name), getattr(want, name)
            if isinstance(b, np.ndarray):
                assert np.array_equal(a, b, equal_nan=True), (where, name)
                compared += 1
        assert compared >= 2, vars(want).keys()
        if solver == "kcross":
            assert np.isfinite(got.delay_ns).all() and got.ok.all(), where
        if solver == "xf":
            assert got.ok[0].sum() == data.shape[1], where
