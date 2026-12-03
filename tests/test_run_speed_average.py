# SPDX-License-Identifier: MIT
"""research/run-speed.md H2: the core's weighted sums of the time
pre-averaging (`cal_chunks.accumulate`) are NumPy's (`accumulate_numpy`) bit
for bit, over several blocks, with flags, skipped rows, zero and negative
zero values and weights."""

import numpy as np
import pytest
from rang import cal_chunks


def _core():
    try:
        from rang import core

        ext = core.extension()
    except Exception:  # noqa: BLE001
        pytest.skip("the extension is not built")
    if not hasattr(ext, "cal_average_accumulate"):
        pytest.skip("the extension lacks cal_average_accumulate")


def block(rng, nrow, nchan, ntarget):
    shape = (nrow, nchan, 4)

    def cplx():
        x = (rng.normal(size=shape) + 1j * rng.normal(size=shape)).astype(np.complex64)
        x[rng.random(shape) < 0.05] = 0
        x.real[rng.random(shape) < 0.05] = -0.0
        x.imag[rng.random(shape) < 0.05] = -0.0
        return x

    weights = rng.uniform(0, 3, shape).astype(np.float32)
    weights[rng.random(shape) < 0.1] = 0
    return {
        "data": cplx(),
        "model": cplx(),
        "weights": weights,
        "flag": rng.random(shape) < 0.2,
        "skip": rng.random(nrow) < 0.1,
        "here": rng.integers(0, ntarget, nrow).astype(np.int64),
    }


@pytest.mark.parametrize("with_data", [True, False])
def test_the_core_sums_are_numpys(with_data):
    _core()
    rng = np.random.default_rng(20261130)
    ntarget, nchan = 37, 5
    shape = (ntarget, nchan, 4)
    sums = []
    for _ in range(2):
        sw = np.zeros(shape)
        swd = np.zeros(shape, np.complex128) if with_data else None
        swm = np.zeros(shape, np.complex128)
        sums.append((sw, swd, swm))
    for k in range(4):
        b = block(rng, 300 + 17 * k, nchan, ntarget)
        for fn, (sw, swd, swm) in zip(
            (cal_chunks.accumulate_numpy, cal_chunks.accumulate), sums, strict=True
        ):
            fn(
                sw, swd, swm, b["data"] if with_data else None, b["model"],
                b["weights"], b["flag"], b["skip"], b["here"],
            )  # fmt: skip
    (a, b) = sums
    for x, y in zip(a, b, strict=True):
        if x is None:
            assert y is None
            continue
        assert x.tobytes() == y.tobytes()


def test_a_broadcast_model_and_weights():
    _core()
    rng = np.random.default_rng(7)
    b = block(rng, 200, 3, 11)
    model = np.broadcast_to(b["model"][:, :1], b["model"].shape)
    weights = np.broadcast_to(b["weights"][:, :, :1], b["weights"].shape)
    out = []
    for fn in (cal_chunks.accumulate_numpy, cal_chunks.accumulate):
        sw = np.zeros((11, 3, 4))
        swd = np.zeros((11, 3, 4), np.complex128)
        swm = np.zeros((11, 3, 4), np.complex128)
        fn(sw, swd, swm, b["data"], model, weights, b["flag"], b["skip"], b["here"])
        out.append((sw.tobytes(), swd.tobytes(), swm.tobytes()))
    assert out[0] == out[1]
