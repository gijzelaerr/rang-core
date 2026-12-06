# SPDX-License-Identifier: MIT
"""`flag.calibrator_model` (research/cal-avg-flag.md): the Rust smooth model
against a NumPy reference, its invariance to the flag stage's baseline
blocks, and the default leaving the flag stage's hash and specs alone."""

import copy
import importlib.util
from pathlib import Path

import numpy as np
import pytest
from rang import core_config, core_flag, core_ms_write, core_tasks
from rang import core_pipeline as pipe

ROOT = Path(__file__).resolve().parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tests" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


needs_writer = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


def _nanmedian(x, axis):
    with np.errstate(all="ignore"):
        import warnings

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            return np.nanmedian(x, axis=axis)


def reference(data, flags, a1, a2, width):
    """NumPy form of core/src/flag_model.rs, per baseline and correlation,
    in float64."""
    out = data.astype(np.complex128).copy()
    ubl = core_flag.unique_baselines(a1, a2)
    _, nchan, ncorr = data.shape
    h = width // 2
    for p, q in ubl:
        rows = np.flatnonzero((a1 == p) & (a2 == q))
        for c in range(ncorr):
            v = data[rows, :, c].astype(np.complex128)
            good = ~flags[rows, :, c] & np.isfinite(v)
            vv = np.where(good, v, complex(np.nan, np.nan))  # NaN in both parts
            s0 = _nanmedian(vv.real, 0) + 1j * _nanmedian(vv.imag, 0)
            s = np.empty(nchan, np.complex128)
            for f in range(nchan):
                w = s0[max(0, f - h) : f + h + 1]
                s[f] = _nanmedian(w.real, 0) + 1j * _nanmedian(w.imag, 0)
            ratio = vv / s[None, :]
            a = _nanmedian(ratio.real, 1) + 1j * _nanmedian(ratio.imag, 1)
            model = a[:, None] * s[None, :]
            keep = np.isfinite(model) & (v != 0)
            out[rows, :, c] = np.where(keep, v - model, v)
    return out


def _case(seed=7, ntime=9, nant=5, nchan=40, ncorr=4, wind=0.1, empty=True):
    rng = np.random.default_rng(seed)
    pairs = [(p, q) for p in range(nant) for q in range(p + 1, nant)]
    a1 = np.array([p for _ in range(ntime) for p, _ in pairs], np.int32)
    a2 = np.array([q for _ in range(ntime) for _, q in pairs], np.int32)
    nrow = len(a1)
    t = np.repeat(np.arange(ntime), len(pairs))
    f = np.arange(nchan)
    gain = (1 + 0.05 * t)[:, None, None] * np.exp(1j * wind * t)[:, None, None]
    band = (3 + np.sin(f / 7.0))[None, :, None] * np.exp(1j * 0.03 * f)[None, :, None]
    data = gain * band * (1 + 0.2 * np.arange(ncorr))[None, None, :]
    data = data + 0.01 * (
        rng.standard_normal((nrow, nchan, ncorr))
        + 1j * rng.standard_normal((nrow, nchan, ncorr))
    )
    data = data.astype(np.complex64)
    flags = rng.random((nrow, nchan, ncorr)) < 0.1
    if empty:
        data[flags & (rng.random(flags.shape) < 0.5)] = 0  # emptied cells
    return data, flags, a1, a2


def test_the_kernel_matches_the_numpy_reference():
    data, flags, a1, a2 = _case()
    width_hz, chan = 7 * 1e6, np.full(data.shape[1], 1e6)
    assert core_flag.model_channels(chan, 7) == 7
    got = core_flag.subtract_calibrator_model(data, flags, a1, a2, chan, 7)
    want = reference(data, flags, a1, a2, 7)
    assert got.dtype == np.complex64 and got.shape == data.shape
    np.testing.assert_allclose(got, want, atol=2e-5)
    # exact zeros stay zero; the input is not changed
    assert (got[data == 0] == 0).all()
    assert width_hz > 0 and not np.shares_memory(got, data)


def test_a_rank_one_calibrator_leaves_noise_and_keeps_a_spike():
    """Exact to the noise for a gain without phase winding, away from the
    band edges (the window is truncated there, not centred)."""
    data, flags, a1, a2 = _case(ntime=11, nchan=64, wind=0.0, empty=False)
    flags[:] = False
    data[5, 20, :] += 5.0  # a narrow, one-dump spike
    out = core_flag.subtract_calibrator_model(data, flags, a1, a2, np.full(64, 1e6), 9)
    rest = np.abs(out).copy()
    assert rest[5, 20].min() > 4.5
    rest[5, 20] = 0
    # the smooth band and gains are gone; what is left is noise-sized
    inner = rest[:, 4:-4]
    assert np.median(inner) < 0.03 and np.percentile(inner, 99) < 0.2


def test_phase_winding_leaves_a_residual():
    """A known limitation (research/cal-avg-flag.md section 8): real and
    imaginary medians taken apart are not exact when the gain phase winds
    (here 1 rad over the scan); the residual is a few per cent of |V|."""
    data, flags, a1, a2 = _case(ntime=11, nchan=64, wind=0.1, empty=False)
    flags[:] = False
    out = core_flag.subtract_calibrator_model(data, flags, a1, a2, np.full(64, 1e6), 9)
    inner = np.abs(out)[:, 4:-4]
    assert 0.03 < np.median(inner) < 0.1


def test_width_is_odd_and_at_least_one():
    chan = np.full(10, 2e6)
    assert core_flag.model_channels(chan, 16) == 9
    assert core_flag.model_channels(chan, 0.1) == 1


@pytest.mark.parametrize("bad", ["flags", "baselines"])
def test_the_kernel_refuses_bad_arguments(bad):
    data, flags, a1, a2 = _case()
    if bad == "flags":
        with pytest.raises(ValueError):
            core_flag.subtract_calibrator_model(
                data, flags[:-1], a1, a2, np.ones(40), 1
            )
    else:
        with pytest.raises(ValueError):
            core_flag.subtract_calibrator_model(
                data, flags, a1[:-1], a2, np.ones(40), 1
            )


def _config(flag):
    raw = {
        "schema": "rang-config",
        "version": 1,
        "flag": {"strategy": "s.yaml", **flag},
    }
    config, errors = core_config.resolve(raw)
    assert not errors, errors
    return config


def test_the_default_leaves_every_stage_hash():
    base = _config({})
    assert base["flag"]["calibrator_model"] == {"mode": "none", "width_mhz": 16.0}
    without = copy.deepcopy(base)
    del without["flag"]["calibrator_model"]
    on = _config({"calibrator_model": {"mode": "smooth"}})
    for stage in core_config.STAGES:
        assert core_config.stage_hash(base, stage) == core_config.stage_hash(
            without, stage
        )
    assert core_config.stage_hash(on, "flag") != core_config.stage_hash(base, "flag")
    assert core_config.stage_hash(on, "calibrate") == core_config.stage_hash(
        base, "calibrate"
    )


@needs_writer
def test_blocks_of_baselines_give_the_group_result(tmp_path):
    """The model is per baseline, so splitting a group into baseline blocks
    (research/w3-chunking.md) changes nothing; specs without the model carry
    no model key."""
    w2 = _load("test_w2_commands")
    ms = w2.make_ms(tmp_path / "x.ms")
    info = pipe.inspect_ms(ms)
    groups = pipe._groups(info["rows"], np.arange(info["nrows"]))
    fields = {k[0] for k in groups}
    plain, _ = core_tasks.plan_flag(
        ms, info, groups, 10**9, "DATA", "replace", w2.STRATEGY, []
    )
    assert all("model_mhz" not in s.params for s in plain)
    out = {}
    for max_rows in (10**9, 7):
        specs, blocks = core_tasks.plan_flag(
            ms, info, groups, max_rows, "DATA", "replace", w2.STRATEGY, [],
            model_fields=fields, model_mhz=1e-3,
        )  # fmt: skip
        assert all(s.params["model_mhz"] == 1e-3 for s in specs)
        flag = np.zeros((info["nrows"], *info["cell"]), bool)
        ex = core_tasks.Executor(1, threads=1)
        try:
            for spec, part in zip(specs, ex.map(specs, None)):
                flag[part["rows"]] = part["flag"]
        finally:
            ex.close()
        out[max_rows] = (flag, sum(blocks))
    assert out[7][1] > out[10**9][1]
    np.testing.assert_array_equal(out[7][0], out[10**9][0])
