# SPDX-License-Identifier: MIT
import numpy as np
import pytest
from rang import core
from rang.core_influence import training_normals
from rang.core_policy import residual_features


def _case(seed=3, nchan=6):
    rng = np.random.default_rng(seed)
    pairs = [(0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3)]
    times = np.repeat([0.0, 1.0, 2.0, 3.0], len(pairs))
    p = np.tile([a for a, _ in pairs], 4).astype(np.int32)
    q = np.tile([b for _, b in pairs], 4).astype(np.int32)
    shape = (len(times), nchan, 4)
    complex_values = lambda: (
        rng.standard_normal(shape) + 1j * rng.standard_normal(shape)
    ).astype(np.complex64)
    data, model = complex_values(), complex_values()
    weights = rng.uniform(0.5, 2.0, shape).astype(np.float32)
    gains = np.eye(2) + 0.1 * (
        rng.standard_normal((2, 2, 4, 2, 2)) + 1j * rng.standard_normal((2, 2, 4, 2, 2))
    )
    valid = np.ones((2, 2, 4), bool)
    tb = (np.unique(times, return_inverse=True)[1] // 2).astype(np.uint32)
    fb = (np.arange(nchan) // (nchan // 2)).astype(np.uint32)
    split = rng.integers(0, 4, (len(times), nchan)).astype(np.uint8)
    return data, model, weights, p, q, tb, fb, gains, valid, split


def _reference_residuals(data, model, p, q, tb, fb, gains):
    gp = gains[tb[:, None], fb[None], p[:, None]]
    gq = gains[tb[:, None], fb[None], q[:, None]]
    m = model.reshape(*model.shape[:2], 2, 2)
    return data - (gp @ m @ gq.conj().swapaxes(-1, -2)).reshape(data.shape)


def test_residuals_losses_and_scores_match_numpy():
    data, model, weights, p, q, tb, fb, gains, valid, split = _case()
    result = core.fused_pass(
        data, weights, p, q, tb, fb, gains, valid, split, model=model
    )
    reference = _reference_residuals(data, model, p, q, tb, fb, gains)
    np.testing.assert_allclose(result.residuals, reference, rtol=0, atol=1e-12)
    mse = np.mean(np.abs(reference) ** 2 * weights, axis=-1)
    for code, name in enumerate(core.SPLITS, start=1):
        np.testing.assert_allclose(
            result.losses()[name], np.mean(mse[split == code]), rtol=1e-12
        )
    z = residual_features(reference * np.sqrt(weights), split == 1, p, q)
    np.testing.assert_allclose(result.scores, z, rtol=0, atol=1e-12)


def test_scalar_model_equals_stored_scalar_model():
    data, _, weights, p, q, tb, fb, gains, valid, split = _case(nchan=4)
    flux = np.array([1.5, 2.0, 2.5, 3.0])
    stored = np.zeros(data.shape, np.complex64)
    stored[..., 0] = stored[..., 3] = flux
    a = core.fused_pass(
        data, weights, p, q, tb, fb, gains, valid, split, scalar_model=flux
    )
    b = core.fused_pass(data, weights, p, q, tb, fb, gains, valid, split, model=stored)
    np.testing.assert_array_equal(a.residuals, b.residuals)


def test_diagonal_blocks_match_full_training_normals():
    data, model, weights, p, q, tb, fb, gains, valid, split = _case(seed=5)
    result = core.fused_pass(
        data, weights, p, q, tb, fb, gains, valid, split, model=model
    )
    rows, chans = np.nonzero(split == 1)
    nf = gains.shape[1]
    h, b, _ = training_normals(
        gains.reshape(-1, 4, 2, 2),
        model[rows, chans].astype(np.complex128).reshape(-1, 2, 2),
        result.residuals[rows, chans].reshape(-1, 2, 2),
        weights[rows, chans].astype(np.float64),
        p[rows],
        q[rows],
        tb[rows] * nf + fb[chans],
    )
    diag_h = result.diag_h.reshape(-1, 4, 8, 8)
    diag_b = result.diag_b.reshape(-1, 4, 8)
    for a in range(4):
        np.testing.assert_allclose(
            diag_h[:, a], h[:, 8 * a : 8 * a + 8, 8 * a : 8 * a + 8], rtol=0, atol=1e-12
        )
        np.testing.assert_allclose(
            diag_b[:, a], b[:, 8 * a : 8 * a + 8], rtol=0, atol=1e-12
        )


def test_invalid_gain_makes_split_loss_unavailable():
    data, model, weights, p, q, tb, fb, gains, valid, split = _case()
    valid = valid.copy()
    valid[0, 0, 1] = False
    result = core.fused_pass(
        data, weights, p, q, tb, fb, gains, valid, split, model=model
    )
    affected = (tb[:, None] == 0) & (fb[None] == 0) & ((p == 1) | (q == 1))[:, None]
    for code, name in enumerate(core.SPLITS, start=1):
        expected = int(np.count_nonzero(affected & (split == code)))
        assert result.invalid_predictions()[name] == expected
        if expected:
            assert result.losses()[name] is None


def test_rejects_ambiguous_model_and_bad_shapes():
    data, model, weights, p, q, tb, fb, gains, valid, split = _case()
    with pytest.raises(ValueError):
        core.fused_pass(data, weights, p, q, tb, fb, gains, valid, split)
    with pytest.raises(ValueError):
        core.fused_pass(
            data, weights[:, :1], p, q, tb, fb, gains, valid, split, model=model
        )
    with pytest.raises(ValueError):
        core.split_labels(train=split == 1, test=split >= 1)


def _noiseless_scalar_case(seed=11, nchan=8):
    rng = np.random.default_rng(seed)
    pairs = [(p, q) for p in range(4) for q in range(p + 1, 4)]
    p = np.array([a for a, _ in pairs] * 2, np.int32)
    q = np.array([b for _, b in pairs] * 2, np.int32)
    truth = np.eye(2) + 0.1 * (
        rng.standard_normal((4, 2, 2)) + 1j * rng.standard_normal((4, 2, 2))
    )
    flux = np.linspace(1.0, 2.0, nchan)
    model = np.zeros((len(p), nchan, 4), np.complex64)
    model[..., 0] = model[..., 3] = flux
    v = (
        truth[p][:, None]
        @ (flux[None, :, None, None] * np.eye(2))
        @ truth[q][:, None].conj().swapaxes(-1, -2)
    )
    data = v.reshape(len(p), nchan, 4).astype(np.complex64)
    return data, model, p, q, truth


def test_complex_solve_recovers_baseline_products():
    data, model, p, q, truth = _noiseless_scalar_case()
    nrow, nchan = data.shape[:2]
    solution = core.solve_complex(
        data,
        np.ones(data.shape, np.float32),
        np.zeros(data.shape, bool),
        np.zeros(nrow, bool),
        p,
        q,
        np.zeros(nrow, np.uint32),
        np.zeros(nchan, np.uint32),
        ntime_bins=1,
        nfreq_bins=1,
        nant=4,
        model=model,
        max_iterations=200,
    )
    assert not solution.flags.any()
    g = solution.gains[0, 0]
    for a in range(4):
        for b in range(a + 1, 4):
            np.testing.assert_allclose(
                g[a] @ g[b].conj().T, truth[a] @ truth[b].conj().T, atol=1e-5
            )


def test_complex_solve_flags_unsupported_antenna():
    data, model, p, q, _ = _noiseless_scalar_case()
    nrow, nchan = data.shape[:2]
    rows = (p == 3) | (q == 3)
    solution = core.solve_complex(
        data,
        np.ones(data.shape, np.float32),
        np.zeros(data.shape, bool),
        rows,
        p,
        q,
        np.zeros(nrow, np.uint32),
        np.zeros(nchan, np.uint32),
        ntime_bins=1,
        nfreq_bins=1,
        nant=4,
        model=model,
    )
    assert solution.flags[0, 0].tolist() == [0, 0, 0, 1]
    np.testing.assert_array_equal(solution.gains[0, 0, 3], np.eye(2))


def test_predict_components_matches_numpy_templates():
    from rang.core_response import SOURCES
    from rang.core_templates import spatial_templates

    rng = np.random.default_rng(4)
    uvw = rng.uniform(-2000, 2000, (12, 3))
    freq = np.linspace(1.0e9, 1.4e9, 5)
    arcmin = np.pi / 10800
    vis, spec = core.predict_components(
        uvw,
        freq,
        np.array([[s["l_arcmin"], s["m_arcmin"]] for s in SOURCES]) * arcmin,
        np.array([0 if s["fwhm_arcmin"] == 0 else 1 for s in SOURCES]),
        np.array([s["flux_jy"] for s in SOURCES]),
        np.array([[s["spectral_index"]] for s in SOURCES]),
        np.ones(len(SOURCES), bool),
        np.full(len(SOURCES), 1.284e9),
        np.array([[s["fwhm_arcmin"] * arcmin] * 2 + [0.0] for s in SOURCES]),
        spectra=True,
    )
    expected = np.sum(spatial_templates(uvw, freq, SOURCES) * spec[:, None, :], axis=0)
    np.testing.assert_allclose(vis, expected, rtol=0, atol=1e-13)
    np.testing.assert_allclose(
        spec[0], 0.06 * (freq / 1.284e9) ** -0.5, rtol=1e-14, atol=0
    )


def test_predict_components_is_bitwise_the_same_at_any_thread_count():
    # predict-par: rows run in parallel blocks, each visibility's component
    # sum keeps the single-threaded order (Rust test against the old loop).
    rng = np.random.default_rng(11)
    nrow, nchan, nsrc = 45, 23, 17
    uvw = rng.uniform(-8000, 8000, (nrow, 3))
    freq = np.linspace(544e6, 1088e6, nchan)
    args = (
        uvw,
        freq,
        rng.uniform(-0.02, 0.02, (nsrc, 2)),
        rng.integers(0, 2, nsrc),
        rng.uniform(-0.5, 2.0, nsrc),
        rng.uniform(-1.0, 0.5, (nsrc, 2)),
        rng.integers(0, 2, nsrc).astype(bool),
        rng.uniform(5e8, 1.5e9, nsrc),
        np.column_stack(
            [
                rng.uniform(0, 1e-4, nsrc),
                rng.uniform(0, 1e-4, nsrc),
                rng.uniform(0, 3, nsrc),
            ]
        ),
    )
    want, spec = core.predict_components(*args, spectra=True, threads=1)
    for threads in (0, 2, 8, 16):
        got, got_spec = core.predict_components(*args, spectra=True, threads=threads)
        assert got.view(np.uint64).tobytes() == want.view(np.uint64).tobytes()
        assert got_spec.tobytes() == spec.tobytes()


def test_predict_recurrence_within_its_tolerance_of_direct(monkeypatch):
    # speed-research P5: the default phase recurrence against
    # RANG_PREDICT_METHOD=direct on MeerKAT UHF's 4,096-channel grid; the
    # tolerance is max |dV| / (sum of each component's peak |S(nu)|) < 1e-9.
    rng = np.random.default_rng(5)
    nrow, nsrc = 9, 13
    freq = 544e6 + 132_812.5 * np.arange(4096)
    args = (
        rng.uniform(-8000, 8000, (nrow, 3)),
        freq,
        rng.uniform(-0.05, 0.05, (nsrc, 2)),
        rng.integers(0, 2, nsrc),
        rng.uniform(-0.5, 2.0, nsrc),
        rng.uniform(-1.0, 0.5, (nsrc, 2)),
        np.zeros(nsrc, bool),
        rng.uniform(5e8, 1.5e9, nsrc),
        np.column_stack(
            [
                rng.uniform(0, 1e-4, nsrc),
                rng.uniform(0, 1e-4, nsrc),
                rng.uniform(0, 3, nsrc),
            ]
        ),
    )
    monkeypatch.delenv("RANG_PREDICT_METHOD", raising=False)
    rec, spec = core.predict_components(*args, spectra=True)
    monkeypatch.setenv("RANG_PREDICT_METHOD", "direct")
    direct = core.predict_components(*args)
    error = np.abs(rec - direct).max() / np.abs(spec).max(axis=1).sum()
    assert 0 < error < 1e-11
    monkeypatch.setenv("RANG_PREDICT_METHOD", "fast")
    with pytest.raises(RuntimeError):
        core.predict_components(*args)
