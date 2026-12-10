# SPDX-License-Identifier: MIT
"""Issue #446: the time mode `nearestvalid` beside `linearvalid`, and an
`interp` key on the `type: A` term. `nearestvalid` takes, per solution
channel and parameter, the nearest unflagged solution (the earlier on a tie)
and flags only where none is unflagged. Neither mode is a default: without
them every apply and every configuration's hash is as before."""

import numpy as np
import pytest
from rang import applycal, cal_apply, core, core_config, core_ms_write
from rang.formats import caltable

NANT, NCHAN = 6, 16
SEED = 20261210


def _have_ext():
    try:
        core.extension()
    except ImportError:
        return False
    return True


needs_ext = pytest.mark.skipif(not _have_ext(), reason="extension not built")


def test_parse_interp_accepts_nearestvalid_in_time_only():
    assert cal_apply.parse_interp("nearestvalid") == (3, 0)
    assert cal_apply.parse_interp("nearestvalid,nearest") == (3, 1)
    assert cal_apply.parse_interp("nearest") == (1, 0)
    for bad in ("linear,nearestvalid", "nearestflag", "nearestvalid,linearvalid"):
        with pytest.raises(ValueError, match="unsupported interp"):
            cal_apply.parse_interp(bad)


def _visibilities(rng, times):
    pairs = [(p, q) for p in range(NANT) for q in range(p + 1, NANT)]
    a1 = np.array([p for _ in times for p, _q in pairs])
    a2 = np.array([q for _ in times for _p, q in pairs])
    t = np.repeat(times, len(pairs))
    shape = (len(t), NCHAN, 4)
    data = (rng.standard_normal(shape) + 1j * rng.standard_normal(shape)).astype(
        np.complex64
    )
    flag = rng.random(shape) < 0.05
    freq = 1.0e9 + 1.0e6 * np.arange(NCHAN)
    return data, flag, t, a1, a2, freq


def _g(slot_times, flags, rng):
    n = len(slot_times)
    g = (1 + 0.2 * rng.standard_normal((n, NANT, 1, 2))) * np.exp(
        1j * rng.uniform(-np.pi, np.pi, (n, NANT, 1, 2))
    )
    sub = {"SPECTRAL_WINDOW": {"CHAN_FREQ": [np.array([1.0e9])]}}
    return caltable.from_gains(
        "G", list(slot_times), list(range(NANT)), g, flags, subtables=sub
    )


def _without(table, drop):
    keep = ~np.asarray(drop)
    main = {k: [v for v, ok in zip(col, keep) if ok] for k, col in table.main.items()}
    return caltable.CalTable(
        table.vis_cal, main, table.subtables, table.keywords, table.info
    )


def _row_flags(table):
    return np.array([np.asarray(f).all() for f in table.main["FLAG"]])


@needs_ext
def test_nearestvalid_is_nearest_without_flags():
    rng = np.random.default_rng(SEED)
    slots = 1000.0 + 60.0 * np.arange(5)
    times = 990.0 + 7.0 * np.arange(50)
    data, flag, t, a1, a2, freq = _visibilities(rng, times)
    g = _g(slots, np.zeros((len(slots), NANT, 1, 2), bool), rng)
    a = cal_apply.apply(data, flag, t, a1, a2, freq, [g], interp="nearest")
    b = cal_apply.apply(data, flag, t, a1, a2, freq, [g], interp="nearestvalid")
    assert a[0].tobytes() == b[0].tobytes()
    assert np.array_equal(a[1], b[1])


@needs_ext
def test_whole_slots_flagged_equal_rows_deleted():
    """Leading, middle, trailing and runs of flagged solutions: `nearestvalid`
    equals `nearest` on the table with those rows deleted; only the antenna
    without an unflagged solution gains flags, `nearest` loses more."""
    rng = np.random.default_rng(SEED + 1)
    slots = 1000.0 + 60.0 * np.arange(8)
    times = 970.0 + 8.0 * np.arange(65)  # data between and beyond the slots
    data, flag, t, a1, a2, freq = _visibilities(rng, times)
    fl = np.zeros((len(slots), NANT, 1, 2), bool)
    fl[:2, 1] = True  # leading
    fl[3, 2] = True  # a middle slot
    fl[6:, 3] = True  # trailing
    fl[2:6, 4] = True  # four in a row
    fl[:, 5] = True  # every slot
    g = _g(slots, fl, rng)
    full = _row_flags(g)
    got, gflag = cal_apply.apply(
        data, flag, t, a1, a2, freq, [g], interp="nearestvalid"
    )
    want, wflag = cal_apply.apply(
        data, flag, t, a1, a2, freq, [_without(g, full)], nant=NANT,
        interp="nearest",
    )  # fmt: skip
    assert got.tobytes() == want.tobytes()
    assert np.array_equal(gflag, wflag)
    new = gflag & ~flag
    has5 = (a1 == 5) | (a2 == 5)
    assert not new[~has5].any() and gflag[has5].all()
    _, nflag = cal_apply.apply(data, flag, t, a1, a2, freq, [g], interp="nearest")
    lost = nflag & ~flag
    for ant in (1, 2, 3, 4):
        assert lost[((a1 == ant) | (a2 == ant)) & ~has5].any()


@needs_ext
def test_one_receptor_flag_matches_the_python_reference():
    rng = np.random.default_rng(SEED + 2)
    slots = 1000.0 + 60.0 * np.arange(6)
    times = 980.0 + 8.0 * np.arange(45)
    data, flag, t, a1, a2, freq = _visibilities(rng, times)
    fl = np.zeros((len(slots), NANT, 1, 2), bool)
    fl[2, 1, 0, 0] = True  # antenna 1 X
    fl[0, 2, 0, 1] = True  # antenna 2 Y at the first slot
    fl[5, 4, 0, 0] = True  # antenna 4 X at the last slot
    fl[:, 3, 0, 0] = True  # antenna 3 X everywhere
    g = _g(slots, fl, rng)
    got, gflag = cal_apply.apply(
        data, flag, t, a1, a2, freq, [g], interp="nearestvalid"
    )
    ref, rflag = caltable.correct(
        data, flag, t, a1, a2, freq, [g], time_interp="nearestvalid"
    )
    assert np.array_equal(gflag, rflag)
    has3 = (a1 == 3) | (a2 == 3)
    assert gflag[has3][:, :, 0].all()
    for ant in (1, 2, 4):
        rows = ((a1 == ant) | (a2 == ant)) & ~has3
        assert np.array_equal(gflag[rows], flag[rows])
    ok = ~gflag
    scale = np.abs(ref).max(axis=2, keepdims=True)
    err = np.abs(got.astype(np.complex128) - ref)
    assert np.all(
        (err <= 1e-6 * np.abs(ref))
        | (err <= 64 * np.finfo(np.float32).eps * scale)
        | ~ok
    )


def test_python_reference_ties_and_all_flagged():
    times = 1000.0 + 60.0 * np.arange(3)
    vals = np.arange(3 * 2, dtype=np.float32).reshape(3, 2, 1)
    flags = np.zeros((3, 2), bool)
    at = np.array([1030.0, 1090.0, 2000.0, 0.0])  # two ties, past the ends
    v, f = caltable._interpolate(times, vals, flags, at, "nearestvalid")
    n, nf = caltable._interpolate(times, vals, flags, at, "nearest")
    assert np.array_equal(v, n) and np.array_equal(f, nf)
    assert v[:, 0, 0].tolist() == [0, 2, 4, 0]  # the earlier slot on a tie
    flags[0, 0] = True  # leading, element 0
    flags[:, 1] = True  # element 1 everywhere
    v, f = caltable._interpolate(times, vals, flags, at, "nearestvalid")
    assert v[:, 0, 0].tolist() == [2, 2, 4, 2]
    assert not f[:, 0].any() and f[:, 1].all()


def _config(a_term):
    raw = {
        "version": 1,
        "calibrate": {
            "refant": 0,
            "primary": {"terms": [{"type": "G"}, a_term]},
        },
    }
    return core_config.resolve(raw)


def test_a_term_interp_key():
    plain, problems = _config({"type": "A"})
    assert problems == []
    a = plain["calibrate"]["primary"]["terms"][1]
    assert "interp" not in a  # absent unless given: the hash is as before
    empty, problems = _config({"type": "A", "interp": []})
    assert problems == []
    assert core_config.stage_hash(empty, "calibrate") == core_config.stage_hash(
        plain, "calibrate"
    )
    for mode in ("nearestvalid", "linearvalid", "nearest", "linearvalid,nearest"):
        config, problems = _config({"type": "A", "interp": [mode]})
        assert problems == [], mode
        assert config["calibrate"]["primary"]["terms"][1]["interp"] == [mode]
        assert core_config.stage_hash(config, "calibrate") != core_config.stage_hash(
            plain, "calibrate"
        )
    _, problems = _config({"type": "A", "interp": ["nearestflag"]})
    assert [p[0] for p in problems] == ["calibrate.primary.terms[1].interp"]
    _, problems = _config({"type": "A", "interp": ["linear", "nearest"]})
    assert [p[0] for p in problems] == ["calibrate.primary.terms[1].interp"]


@pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
@pytest.mark.parametrize("mode", [None, "nearestvalid"])
def test_a_step_applies_with_its_interp(tmp_path, monkeypatch, mode):
    from test_c2e_calibrate import CONFIG, calibrator_ms
    from test_w2_commands import STRATEGY, cli

    seen = []
    real = applycal.applycal

    def spy(ms, tables, *args, **kwargs):
        seen.append(list(kwargs.get("interp") or []))
        return real(ms, tables, *args, **kwargs)

    monkeypatch.setattr(applycal, "applycal", spy)
    ms = calibrator_ms(tmp_path / "x.ms")
    (tmp_path / "strategy.yaml").write_text(STRATEGY, encoding="utf-8")
    text = CONFIG.replace("[calibrate, apply]", "[calibrate]")
    if mode:
        text = text.replace(
            "{type: A, name: A}", f"{{type: A, name: A, interp: [{mode}]}}"
        )
    config = tmp_path / "config.yaml"
    config.write_text(text, encoding="utf-8")
    state = cli("calibrate", config, ms)
    assert state["stages"]["calibrate"]["status"] == "done"
    assert seen == [[mode or "linear"] * 3]
