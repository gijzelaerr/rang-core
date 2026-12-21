# SPDX-License-Identifier: MIT
"""Issue #569: `snel.cal_gain.model_divided` via the Rayon in-place Rust kernel
(`snel._core.cal_model_divided`) is byte-identical to the NumPy reference
(`snel.cal_gain._model_divided`) across IEEE-754 special values, flagged and
zero-weight mixes, memory layouts, thread counts, and end-to-end phase solves."""

import hashlib
import os
import subprocess
import sys

import numpy as np
import pytest
from snel import cal_gain, core
from test_e2_average_time import budget, cal_ms, unit  # noqa: F401


def _same_bytes(got, want):
    assert len(got) == len(want)
    for g, w in zip(got, want):
        assert g.dtype == w.dtype
        assert g.shape == w.shape
        assert g.tobytes() == w.tobytes()


def _special_f32():
    pos_nan = np.array([0x7FC00000], dtype=np.uint32).view(np.float32)[0]
    neg_nan = np.array([0xFFC00000], dtype=np.uint32).view(np.float32)[0]
    min_sub = np.array([0x00000001], dtype=np.uint32).view(np.float32)[0]
    neg_sub = np.array([0x80000001], dtype=np.uint32).view(np.float32)[0]
    max_sub = np.array([0x007FFFFF], dtype=np.uint32).view(np.float32)[0]
    return np.array(
        [
            0.0,
            -0.0,
            min_sub,
            neg_sub,
            max_sub,
            1e-30,
            -1e-30,
            1.25,
            -2.5,
            3e38,
            -3e38,
            np.inf,
            -np.inf,
            pos_nan,
            neg_nan,
        ],
        dtype=np.float32,
    )


def test_special_values_exhaustive_bit_identical():
    """Every 4-tuple `(dr, di, mr, mi)` over 15 IEEE-754 special `float32`
    values (`15^4 = 50,625` pairs, crossing multiple 16,384-cell Rayon blocks),
    cycled across special weights and flagged/unflagged states on both parallel
    hands, matches `_model_divided` bit for bit on all 38,025 non-NaN-datum
    tuples (NaN and zero signs included) and on all untouched cells, weights,
    models, and flags, and agrees in NaN-ness where an active datum already
    carries NaN (whose `(+NaN) + (-NaN)` sign bit is C-compiler-dependent)."""
    vals = _special_f32()
    nv = len(vals)
    # First 13 entries are non-NaN (±0.0, subnormals, ±1e-30, finite, ±3e38, ±inf):
    # every bit (including NaN signs from 0/0, inf/inf, 0*inf) matches _model_divided.
    non_nan = vals[:13]
    nn_grid = np.stack(
        np.meshgrid(non_nan, non_nan, vals, vals, indexing="ij"), axis=-1
    ).reshape(-1, 4)
    assert len(nn_grid) == 13 * 13 * nv * nv  # 38,025 tuples

    w_special = np.array(
        [0.0, -0.0, vals[2], 1.0, 2.75, 3e38, np.inf, -np.inf, vals[-2], vals[-1]],
        dtype=np.float32,
    )
    idx = np.arange(len(nn_grid))

    for flag_mode in ("unflagged", "mixed"):
        ncell = len(nn_grid)
        data_f32 = np.empty((ncell, 8), dtype=np.float32)
        model_f32 = np.empty((ncell, 8), dtype=np.float32)
        data_f32[:, 0] = nn_grid[:, 0]
        data_f32[:, 1] = nn_grid[:, 1]
        model_f32[:, 0] = nn_grid[:, 2]
        model_f32[:, 1] = nn_grid[:, 3]
        rolled = np.roll(nn_grid, 137, axis=0)
        data_f32[:, 6] = rolled[:, 0]
        data_f32[:, 7] = rolled[:, 1]
        model_f32[:, 6] = rolled[:, 2]
        model_f32[:, 7] = rolled[:, 3]
        # Cross hands 1 & 2 carry all 15 specials (-0.0 and -NaN included) untouched.
        data_f32[:, 2] = vals[idx % nv]
        data_f32[:, 3] = vals[(idx * 3 + 1) % nv]
        data_f32[:, 4] = vals[(idx * 7 + 2) % nv]
        data_f32[:, 5] = vals[(idx * 11 + 4) % nv]
        model_f32[:, 2] = vals[(idx * 5 + 3) % nv]
        model_f32[:, 3] = vals[(idx * 13 + 6) % nv]
        model_f32[:, 4] = vals[(idx * 2 + 8) % nv]
        model_f32[:, 5] = vals[(idx * 9 + 10) % nv]

        data = data_f32.view(np.complex64).reshape(195, 195, 4)
        model = model_f32.view(np.complex64).reshape(195, 195, 4)
        weights = w_special[
            (np.arange(ncell * 4).reshape(ncell, 4) * 3) % len(w_special)
        ].reshape(195, 195, 4)
        if flag_mode == "unflagged":
            flag = np.zeros((195, 195, 4), dtype=bool)
        else:
            flag = (np.arange(ncell * 4).reshape(195, 195, 4) % 3) == 0

        kept = [a.copy() for a in (data, model, weights, flag)]
        with np.errstate(all="ignore"):
            want = cal_gain._model_divided(data, model, weights, flag)
            got = cal_gain.model_divided(data, model, weights, flag)
        _same_bytes(got, want)
        assert all(g.flags.writeable and g.base is None for g in got)
        _same_bytes((data, model, weights, flag), kept)

    # Full 15^4 = 50,625 grid (pre-existing ±NaN in data included): model, weights,
    # flag, cross hands, and !ok parallel hands are strict byte-identical; active
    # NaN outputs match in NaN mask and non-NaN bits.
    full = np.stack(
        np.meshgrid(vals, vals, vals, vals, indexing="ij"), axis=-1
    ).reshape(-1, 4)
    ncell = len(full)
    d_full = np.zeros((ncell, 8), np.float32)
    m_full = np.zeros((ncell, 8), np.float32)
    d_full[:, 0], d_full[:, 1] = full[:, 0], full[:, 1]
    m_full[:, 0], m_full[:, 1] = full[:, 2], full[:, 3]
    d_full[:, 6], d_full[:, 7] = full[::-1, 0], full[::-1, 1]
    m_full[:, 6], m_full[:, 7] = full[::-1, 2], full[::-1, 3]
    data = d_full.view(np.complex64).reshape(225, 225, 4)
    model = m_full.view(np.complex64).reshape(225, 225, 4)
    weights = w_special[
        (np.arange(ncell * 4).reshape(ncell, 4) * 7) % len(w_special)
    ].reshape(225, 225, 4)
    flag = (np.arange(ncell * 4).reshape(225, 225, 4) % 4) == 0
    with np.errstate(all="ignore"):
        wd, wm, ww, wf = cal_gain._model_divided(data, model, weights, flag)
        gd, gm, gw, gf = cal_gain.model_divided(data, model, weights, flag)
    _same_bytes((gm, gw, gf), (wm, ww, wf))
    gd_f, wd_f = gd.view(np.float32), wd.view(np.float32)
    assert np.array_equal(np.isnan(gd_f), np.isnan(wd_f))
    keep = ~np.isnan(wd_f)
    assert gd_f[keep].tobytes() == wd_f[keep].tobytes()
    # Flagged / zero-model / NaN-model parallel hands preserve exact input NaN sign bits.
    assert gd[gf].view(np.uint64).tobytes() == wd[wf].view(np.uint64).tobytes()


def test_flagged_zero_weight_and_layouts_bit_identical():
    """Mixed flagged / unflagged / zero-weight / subnormal-model arrays across
    multiple Rayon blocks, non-3D ranks, broadcast views, Fortran order, and
    negative-stride slices all match `_model_divided` bit for bit."""
    rng = np.random.default_rng(56901)
    shape = (197, 257, 4)  # 50,629 cells > 3 * 16,384
    data = (rng.normal(size=shape) + 1j * rng.normal(size=shape)).astype(np.complex64)
    model = (rng.normal(size=shape) + 1j * rng.normal(size=shape)).astype(np.complex64)
    weights = rng.uniform(0.0, 4.0, size=shape).astype(np.float32)
    flag = rng.random(size=shape) < 0.35

    # Inject dense zero weights (+0.0 and -0.0), zero models, sub-f32 |M|^2, and non-finites.
    weights[rng.random(size=shape) < 0.2] = 0.0
    weights[rng.random(size=shape) < 0.1] = -0.0
    model[rng.random(size=shape) < 0.15] = 0.0
    model[rng.random(size=shape) < 0.05] = np.complex64(1e-30 + 1e-30j)
    nan_mask = rng.random(size=shape) < 0.02
    model.real[nan_mask] = np.nan
    inf_mask = rng.random(size=shape) < 0.02
    data.real[inf_mask] = np.inf
    data.imag[inf_mask] = -np.inf
    dnan_mask = rng.random(size=shape) < 0.02
    data.real[dnan_mask] = np.nan
    data.imag[dnan_mask] = 0.0
    # Avoid simultaneous data=NaN on model=±inf where (+NaN)+(-NaN) sign is compiler-dependent.
    model[dnan_mask & ~np.isfinite(model)] = np.complex64(1.5 - 0.5j)

    with np.errstate(all="ignore"):
        _same_bytes(
            cal_gain.model_divided(data, model, weights, flag),
            cal_gain._model_divided(data, model, weights, flag),
        )
        # Fortran-contiguous and negative-stride inputs.
        f_args = (
            np.asfortranarray(data[:29, :31]),
            np.asfortranarray(model[:29, :31]),
            np.asfortranarray(weights[:29, :31]),
            np.asfortranarray(flag[:29, :31]),
        )
        _same_bytes(cal_gain.model_divided(*f_args), cal_gain._model_divided(*f_args))
        rev = (data[:31, ::-1], model[:31, ::-1], weights[:31, ::-1], flag[:31, ::-1])
        _same_bytes(cal_gain.model_divided(*rev), cal_gain._model_divided(*rev))
        # Broadcast, non-3D (1-D, 2-D, 4-D), empty, and >4 correlations fallback.
        bcast = (data[:25, :19], model[:1, :1], weights[:25, :1], False)
        _same_bytes(cal_gain.model_divided(*bcast), cal_gain._model_divided(*bcast))
        for other_shape in (
            (4,),
            (17, 4),
            (3, 5, 7, 4),
            (0, 16, 4),
            (5, 0, 4),
            (4, 7, 5),
        ):
            d = (
                rng.normal(size=other_shape) + 1j * rng.normal(size=other_shape)
            ).astype(np.complex64)
            m = (
                rng.normal(size=other_shape) + 1j * rng.normal(size=other_shape)
            ).astype(np.complex64)
            w = rng.uniform(0.0, 2.0, size=other_shape).astype(np.float32)
            fl = rng.random(size=other_shape) < 0.25
            _same_bytes(
                cal_gain.model_divided(d, m, w, fl),
                cal_gain._model_divided(d, m, w, fl),
            )

    with pytest.raises(IndexError):
        cal_gain.model_divided(
            np.zeros((4, 5, 2), np.complex64),
            np.ones((4, 5, 2), np.complex64),
            np.ones((4, 5, 2), np.float32),
            np.zeros((4, 5, 2), bool),
        )


def test_every_thread_count_bit_identical():
    """Subprocesses pinned to `RAYON_NUM_THREADS` in `{1, 2, 3, 4, 8}` produce
    the exact SHA-256 digest of `_model_divided`."""
    script = """
import hashlib
import numpy as np
from snel import cal_gain

rng = np.random.default_rng(56902)
shape = (163, 257, 4)  # 41,891 cells > 2 * 16,384
data = (rng.normal(size=shape) + 1j * rng.normal(size=shape)).astype(np.complex64)
model = (rng.normal(size=shape) + 1j * rng.normal(size=shape)).astype(np.complex64)
weights = rng.uniform(0.0, 3.0, size=shape).astype(np.float32)
flag = rng.random(size=shape) < 0.3
weights[rng.random(size=shape) < 0.2] = 0.0
weights[rng.random(size=shape) < 0.05] = -0.0
model[rng.random(size=shape) < 0.1] = 0.0
model[rng.random(size=shape) < 0.03] = np.complex64(1e-30)
model.reshape(-1)[::997] = np.nan
data.reshape(-1)[::991] = np.inf

def digest(arrays):
    h = hashlib.sha256()
    for a in arrays:
        h.update(a.tobytes())
    return h.hexdigest()

with np.errstate(all="ignore"):
    want = digest(cal_gain._model_divided(data, model, weights, flag))
    got = digest(cal_gain.model_divided(data, model, weights, flag))
assert got == want, f"{got} != {want}"
print(got)
"""
    digests = set()
    for threads in (1, 2, 3, 4, 8):
        env = dict(os.environ)
        env["RAYON_NUM_THREADS"] = str(threads)
        proc = subprocess.run(
            [sys.executable, "-c", script],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        digests.add(proc.stdout.strip())
    assert len(digests) == 1


def test_end_to_end_casa_phase_weights_solve_bit_identical(
    cal_ms,  # noqa: F811
    monkeypatch,
):
    """End-to-end `gaincal(..., calmode='p', casa_phase_weights=True)` tables
    are byte-identical against `_model_divided`, unchunked and chunked, with
    and without time pre-averaging."""
    ms = cal_ms
    mdl = unit(ms, 0, (1.2, 0.0, 0.0, 0.9))
    for avg_time, bud in ((False, None), (True, None), (True, budget(1600))):
        kw = {
            "field_id": 0,
            "solint": "inf" if avg_time else "int",
            "calmode": "p",
            "refant": 0,
            "minblperant": 2,
            "minsnr": 0.0,
            "model": mdl,
            "weight_column": "WEIGHT",
            "casa_phase_weights": True,
            "average_time": avg_time,
            "average_freq": True,
            "budget": bud,
        }
        got, _, _ = cal_gain.gaincal(ms, **kw)
        with monkeypatch.context() as mp:
            mp.setattr(cal_gain, "model_divided", cal_gain._model_divided)
            want, _, _ = cal_gain.gaincal(ms, **kw)
        for col in ("CPARAM", "FLAG", "PARAMERR", "SNR", "TIME", "INTERVAL"):
            _same_bytes([np.asarray(got.column(col))], [np.asarray(want.column(col))])


def test_cal_model_divided_extension_guards():
    """`snel._core.cal_model_divided` rejects mismatched lengths, non-contiguous
    slices, and read-only buffers."""
    ext = core.extension()
    d = np.zeros(8, np.float32)
    m = np.ones(8, np.float32)
    w = np.ones(4, np.float32)
    f = np.zeros(4, np.uint8)
    with pytest.raises(ValueError, match="data"):
        ext.cal_model_divided(2, d, m, w, f)
    d2 = np.zeros(16, np.float32)[::2]
    with pytest.raises((ValueError, TypeError)):
        ext.cal_model_divided(1, d2, m, w, f)
    d_ro = d.copy()
    d_ro.flags.writeable = False
    with pytest.raises((ValueError, TypeError)):
        ext.cal_model_divided(1, d_ro, m, w, f)
    _ = hashlib.sha256(d.tobytes()).hexdigest()
