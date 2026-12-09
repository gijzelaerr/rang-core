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


def _gauge_core():
    _core()
    from rang import core

    if not hasattr(core.extension(), "cal_average_accumulate_gauge"):
        pytest.skip("the extension lacks cal_average_accumulate_gauge")


def _gauge_sums(fn, blocks, ntarget, nchan):
    sg = np.zeros((ntarget, nchan, 4))
    swg = np.zeros((ntarget, nchan, 4), np.complex128)
    for b in blocks:
        fn(sg, swg, b["model"], b["weights"], b["flag"], b["skip"], b["here"])
    return sg.tobytes(), swg.tobytes()


def _canonical(sums):
    """The sums' bytes with every NaN the same NaN (its sign bit cleared)."""
    out = []
    for x in sums:
        v = np.frombuffer(x, np.float64).copy()
        v[np.isnan(v)] = np.nan
        out.append(np.abs(v, where=np.isnan(v), out=v).tobytes())
    return tuple(out)


def _gauge_blocks(rng, nchan, nonfinite):
    blocks = []
    for nrow, ntarget in ((300, 37), (500, 3), (40, 40), (700, 2), (1, 5)):
        b = block(rng, nrow, nchan, ntarget)
        if nonfinite:
            bad = b["flag"] & (rng.random(b["flag"].shape) < 0.3)
            b["model"][bad] = np.nan
            b["model"].real[b["flag"] & (rng.random(b["flag"].shape) < 0.1)] = np.inf
        b["flag"][..., 3] |= rng.random((nrow, nchan)) < 0.2
        blocks.append((b, ntarget))
    return blocks


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_the_core_gauge_sums_are_numpys(seed):
    """Issue #80: Df's gauge sums in the core are NumPy's bit for bit, with
    XX used with YY flagged, skipped rows, empty targets, and segments of 1,
    2-8, 9-129 and over 129 rows."""
    _gauge_core()
    rng = np.random.default_rng(20261209 + seed)
    nchan = 6
    for b, ntarget in _gauge_blocks(rng, nchan, nonfinite=False):
        ref = _gauge_sums(cal_chunks.accumulate_gauge_numpy, [b], ntarget, nchan)
        got = _gauge_sums(cal_chunks.accumulate_gauge, [b], ntarget, nchan)
        assert ref == got
    # Several blocks into one running sum.
    same = [block(rng, 260, nchan, 37) for _ in range(4)]
    ref = _gauge_sums(cal_chunks.accumulate_gauge_numpy, same, 37, nchan)
    assert ref == _gauge_sums(cal_chunks.accumulate_gauge, same, 37, nchan)


@pytest.mark.filterwarnings("ignore::RuntimeWarning")
@pytest.mark.parametrize("seed", [0, 1, 2])
def test_nonfinite_gauge_models_give_numpys_nans(seed):
    """NaN and infinite models under flags (not zeroed, as NumPy's product
    keeps them): the same bits except the sign of a NaN (x86 gives the
    sign of whichever NaN operand an add meets first), NaN in the same
    cells."""
    _gauge_core()
    rng = np.random.default_rng(seed)
    for b, ntarget in _gauge_blocks(rng, 6, nonfinite=True):
        ref = _gauge_sums(cal_chunks.accumulate_gauge_numpy, [b], ntarget, 6)
        got = _gauge_sums(cal_chunks.accumulate_gauge, [b], ntarget, 6)
        assert _canonical(ref) == _canonical(got)


def test_a_broadcast_gauge_model_and_weights():
    _gauge_core()
    rng = np.random.default_rng(11)
    b = block(rng, 200, 3, 11)
    b["model"] = np.broadcast_to(b["model"][:, :1], b["model"].shape)
    b["weights"] = np.broadcast_to(b["weights"][:, :, :1], b["weights"].shape)
    ref = _gauge_sums(cal_chunks.accumulate_gauge_numpy, [b], 11, 3)
    assert ref == _gauge_sums(cal_chunks.accumulate_gauge, [b], 11, 3)
