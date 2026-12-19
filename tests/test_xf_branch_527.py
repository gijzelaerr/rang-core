"""Issue #527: Xf's 180-degree branch where the calibrator's polarised flux
is weak or its angle departs from the model (UHF 3C 286 below ~750 MHz)."""

import copy
import warnings
from pathlib import Path

import numpy as np
import pytest
from rang import cal_pol, core_config, simtruth

pytest.importorskip("rang._core")


def _array(nant, ntime):
    a1, a2 = np.triu_indices(nant, 1)
    nbl = len(a1)
    return np.tile(a1, ntime), np.tile(a2, ntime), np.repeat(np.arange(ntime), nbl)


def _loaded(data, model, a1, a2, freq, nant, weights):
    nrow = data.shape[0]
    return cal_pol.Loaded(
        ms=Path("unit.ms"),
        field_id=0,
        rows=np.arange(nrow),
        cols={
            "ANTENNA1": a1,
            "ANTENNA2": a2,
            "TIME": np.zeros(nrow),
            "SCAN_NUMBER": np.ones(nrow, int),
        },
        data=np.ascontiguousarray(data, np.complex64),
        model=np.ascontiguousarray(model, np.complex64),
        weights=np.ascontiguousarray(weights, np.float32),
        flag=np.zeros(data.shape, bool),
        flag_row=np.zeros(nrow, bool),
        freq=np.asarray(freq, float),
        nant=nant,
        names=[f"m{a:03d}" for a in range(nant)],
        positions=np.arange(3 * nant, dtype=float).reshape(nant, 3),
        time_bin=np.zeros(nrow, np.int64),
        keys=[(0, 0)],
        angles=None,
    )


def _uhf_case(seed=527, nchan=256, noise=0.05):
    """The reported shape: a 3C 286-like model with constant p and angle; the
    true source has p falling to 0.5 % and its angle turned by 90 degrees in
    680-750 MHz (so its Q, U have the model's opposite sign there). The
    instrument's cross-hand phase is smooth across the band."""
    rng = np.random.default_rng(seed)
    nant, ntime = 10, 6
    a1, a2, t = _array(nant, ntime)
    nrow = len(a1)
    freq = 544e6 + 544e6 * (np.arange(nchan) + 0.5) / nchan
    mhz = freq / 1e6
    pa = np.linspace(-1.0, 1.2, ntime)[t]
    i_jy, p_model, chi = 10.0, 0.098, 0.576
    stretch = (mhz > 680) & (mhz < 750)
    p_true = np.where(stretch, 0.005, p_model)
    chi_true = np.where(stretch, chi + np.pi / 2, chi)

    def coherency(p, angle):
        out = np.empty((nrow, nchan, 4), complex)
        for c in range(nchan):
            s = np.array([i_jy, i_jy * p[c] * np.cos(2 * angle[c]),
                          i_jy * p[c] * np.sin(2 * angle[c]), 0.0])  # fmt: skip
            out[:, c] = simtruth.stokes_coherency(s)[None]
        return simtruth.rotate(out, pa, pa)

    model = coherency(np.full(nchan, p_model), np.full(nchan, chi))
    data = coherency(p_true, chi_true)
    x = np.exp(1j * (0.6 + 0.8 * np.sin(np.arange(nchan) / 40)))
    data[..., 1] *= x
    data[..., 2] *= np.conj(x)
    data += noise * (rng.normal(size=data.shape) + 1j * rng.normal(size=data.shape))
    weights = np.full(data.shape, 1.0 / max(noise, 0.01) ** 2, np.float32)
    return _loaded(data, model, a1, a2, freq, nant, weights), x, stretch


def _off_by(got, want):
    return np.abs(np.angle(got / want))


def test_closed_form_jumps_in_the_weak_stretch_and_continuous_fixes_it():
    ld, x, stretch = _uhf_case()
    sol = cal_pol.xf_solve(ld)
    off = _off_by(sol.x[0], x)
    # CASA's closed form: the stretch sits on the other branch.
    assert np.median(off[stretch]) > np.radians(150)
    assert np.max(off[~stretch]) < np.radians(5)
    moved, flipped = cal_pol.continuous_branch(sol.x, sol.ok, sol.err)
    assert flipped[0, stretch].mean() > 0.9 and not flipped[0, ~stretch].any()
    assert np.max(_off_by(moved[0], x)) < np.radians(60)
    assert np.median(_off_by(moved[0, stretch], x[stretch])) < np.radians(30)


def test_continuous_branch_leaves_a_clean_solution_alone():
    ld, x, _ = _uhf_case(noise=0.0)
    ld.data[...] = ld.model
    ld.data[..., 1] *= x
    ld.data[..., 2] *= np.conj(x)
    sol = cal_pol.xf_solve(ld)
    moved, flipped = cal_pol.continuous_branch(sol.x, sol.ok, sol.err)
    assert not flipped.any() and np.array_equal(moved, sol.x)


def test_walk_crosses_flags_and_starts_at_the_best_channel():
    nchan = 40
    truth = np.exp(1j * np.linspace(0, 2.5, nchan))[None]
    x = truth.copy()
    x[0, 5:12] *= -1
    x[0, 30:] *= -1
    ok = np.ones((1, nchan), bool)
    ok[0, 20:23] = False
    err = np.full((1, nchan), 0.1)
    err[0, 35] = 0.001  # the seed lies in a flipped stretch: it defines the branch
    moved, flipped = cal_pol.continuous_branch(x, ok, err)
    assert np.allclose(moved[0, ok[0]], -truth[0, ok[0]])
    assert flipped[0].sum() == ok.sum() - 7 - 10
    assert np.array_equal(moved[0, ~ok[0]], x[0, ~ok[0]])
    ranges = cal_pol.branch_ranges(flipped, np.arange(nchan) * 1e6)
    assert [r["channels"] for r in ranges] == [[0, 4], [12, 19], [23, 29]]


def _xf(monkeypatch, ld, **kw):
    monkeypatch.setattr(cal_pol, "_chunked", lambda *a, **k: (ld, None))
    monkeypatch.setattr(cal_pol, "_table", lambda *a, **k: None)  # no MS here
    return cal_pol.xf(Path("unit.ms"), field_id=3, **kw)


def test_xf_warns_by_default_and_moves_with_continuous(monkeypatch):
    ld, x, stretch = _uhf_case()
    with pytest.warns(cal_pol.XfBranchJump, match=r"Xf field 3: .*\(issue #527\)"):
        _, sol, _ = _xf(monkeypatch, copy.deepcopy(ld))
    assert np.median(_off_by(sol.x[0, stretch], x[stretch])) > np.radians(150)
    jumps = sol.settings["branch_jumps"]
    assert jumps and all(680 <= r["from_mhz"] and r["to_mhz"] <= 750 for r in jumps)
    with pytest.warns(cal_pol.XfBranchJump, match="moved to the continuous branch"):
        _, fixed, _ = _xf(monkeypatch, copy.deepcopy(ld), branch="continuous")
    assert np.median(_off_by(fixed.x[0, stretch], x[stretch])) < np.radians(30)
    assert fixed.settings["branch_moved"] >= stretch.sum() * 0.9
    with pytest.raises(ValueError, match="casa or continuous"):
        _xf(monkeypatch, copy.deepcopy(ld), branch="unwrap")


def test_no_warning_on_a_smooth_solution(monkeypatch):
    ld, x, _ = _uhf_case(noise=0.0)
    ld.data[...] = ld.model
    ld.data[..., 1] *= x
    ld.data[..., 2] *= np.conj(x)
    with warnings.catch_warnings():
        warnings.simplefilter("error", cal_pol.XfBranchJump)
        _, sol, _ = _xf(monkeypatch, ld, branch="continuous")
    assert "branch_jumps" not in sol.settings and sol.settings["branch_moved"] == 0


def _config(xf=None):
    term = {"type": "Xf", "name": "Xf", "field": "xcal"}
    if xf:
        term.update(xf)
    raw = {
        "schema": "rang-config",
        "version": 1,
        "calibrate": {"polcal": {"terms": [term]}},
    }
    return core_config.resolve(raw)


def test_branch_is_absent_from_the_hash_unless_given():
    off, errors = _config()
    assert not errors, errors
    on, errors = _config({"branch": "continuous"})
    assert not errors, errors
    _, errors = _config({"branch": "casa"})
    assert not errors, errors
    terms = [
        off["calibrate"]["polcal"]["terms"][0],
        on["calibrate"]["polcal"]["terms"][0],
    ]
    assert "branch" not in terms[0] and terms[1]["branch"] == "continuous"
    assert core_config.stage_hash(on, "calibrate") != core_config.stage_hash(
        off, "calibrate"
    )
    assert core_config.stage_hash(on, "flag") == core_config.stage_hash(off, "flag")
    _, errors = _config({"branch": "unwrap"})
    assert errors


def _transition_case(seed=598, nchan=256, noise=0.8):
    """Issue #598: the calibrator's Q, U fall through zero across 580-780 MHz
    (scale -1 below, +1 above), so the lower band sits on the other branch
    and the channels around 680 MHz have an Xf SNR below 3."""
    rng = np.random.default_rng(seed)
    nant, ntime = 10, 6
    a1, a2, t = _array(nant, ntime)
    nrow = len(a1)
    freq = 544e6 + 544e6 * (np.arange(nchan) + 0.5) / nchan
    pa = np.linspace(-1.0, 1.2, ntime)[t]
    i_jy, p, chi = 10.0, 0.098, 0.576
    scale = np.clip((freq / 1e6 - 680.0) / 100.0, -1.0, 1.0)

    def coherency(k):
        out = np.empty((nrow, nchan, 4), complex)
        for c in range(nchan):
            s = i_jy * p * k[c] * np.array([0.0, np.cos(2 * chi), np.sin(2 * chi), 0])
            s[0] = i_jy
            out[:, c] = simtruth.stokes_coherency(s)[None]
        return simtruth.rotate(out, pa, pa)

    model = coherency(np.ones(nchan))
    data = coherency(scale)
    x = np.exp(1j * (0.6 + 0.8 * np.sin(np.arange(nchan) / 40)))
    data[..., 1] *= x
    data[..., 2] *= np.conj(x)
    data += noise * (rng.normal(size=data.shape) + 1j * rng.normal(size=data.shape))
    weights = np.full(data.shape, 1.0 / noise**2, np.float32)
    return _loaded(data, model, a1, a2, freq, nant, weights)


def test_continuous_records_every_moved_channel_in_a_noisy_transition(monkeypatch):
    # Issue #598: the record and the warning listed only the moved channels
    # with SNR >= 3, so they stopped short of the move's upper end.
    ld = _transition_case()
    ref = cal_pol.xf_solve(copy.deepcopy(ld))
    _, flipped = cal_pol.continuous_branch(ref.x, ref.ok, ref.err)
    low = flipped & (1.0 / ref.err < cal_pol.BRANCH_MIN_SNR)
    assert low.sum() >= 3 and (flipped & ~low).sum() >= 10  # not vacuous
    top = float(ld.freq[np.flatnonzero(flipped[0])[-1]]) / 1e6
    with pytest.warns(cal_pol.XfBranchJump) as caught:
        _, sol, _ = _xf(monkeypatch, copy.deepcopy(ld), branch="continuous")
    jumps = sol.settings["branch_jumps"]
    n = sum(r["channels"][1] - r["channels"][0] + 1 for r in jumps)
    assert n == flipped.sum() == sol.settings["branch_moved"]
    assert sum(r["low_snr"] for r in jumps) == low.sum()
    marked = [
        c for r in jumps for a, b in r["low_snr_channels"] for c in range(a, b + 1)
    ]
    assert marked == list(np.flatnonzero(low[0]))
    assert max(r["to_mhz"] for r in jumps) == round(top, 4)
    text = str(caught[0].message)
    assert f"{n} channel(s)" in text and f"{low.sum()} of them below SNR 3" in text
    assert f"-{top:.2f} MHz" in text
    # Only the record and the warning change: the solution is the move.
    moved, _ = cal_pol.continuous_branch(ref.x, ref.ok, ref.err)
    assert np.array_equal(sol.x, moved)
    # Branch casa keeps its record: the SNR >= 3 channels only, unmarked.
    with pytest.warns(cal_pol.XfBranchJump):
        _, kept, _ = _xf(monkeypatch, copy.deepcopy(ld))
    assert kept.settings["branch_jumps"] == cal_pol.branch_ranges(
        flipped & ~low, ld.freq
    )
    assert np.array_equal(kept.x, ref.x)


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_noisy_stretch_does_not_carry_the_branch_across(seed):
    # At SNR ~2 in the stretch, its low-SNR channels are referred to the
    # confident ones (pass 2) and cannot turn the rest of the band over.
    ld, x, stretch = _uhf_case(seed=seed, nchan=1024, noise=0.4)
    sol = cal_pol.xf_solve(ld)
    moved, _ = cal_pol.continuous_branch(sol.x, sol.ok, sol.err)
    off = _off_by(moved[0], x)
    assert not (off[~stretch] > np.pi / 2).any()
    assert (off[stretch] > np.pi / 2).mean() < 0.05
