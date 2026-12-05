# SPDX-License-Identifier: MIT
"""calinterp-edge (research/calinterp-edge.md): the time mode `linearvalid`.
`linear` flags the result where either bracketing solution is flagged (CASA's
`CTTimeInterp1`); `linearvalid` interpolates over each element's unflagged
solutions and flags only where none is. Where whole slots are flagged it
equals `linear` on the table with those rows deleted."""

import numpy as np
import pytest
from rang import cal_apply, core
from rang.formats import caltable

NANT, NCHAN = 6, 16
SEED = 20261205


def _have_ext():
    try:
        core.extension()
    except ImportError:
        return False
    return True


needs_ext = pytest.mark.skipif(not _have_ext(), reason="extension not built")


def test_parse_interp_accepts_linearvalid_in_time_only():
    assert cal_apply.parse_interp("linearvalid") == (2, 0)
    assert cal_apply.parse_interp("linearvalid,nearest") == (2, 1)
    assert cal_apply.parse_interp("linear") == (0, 0)
    for bad in ("linear,linearvalid", "linearflag", "linearvalid,linearflag"):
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
    """`table` without the rows where `drop[row]`."""
    keep = ~np.asarray(drop)
    main = {k: [v for v, ok in zip(col, keep) if ok] for k, col in table.main.items()}
    return caltable.CalTable(
        table.vis_cal, main, table.subtables, table.keywords, table.info
    )


def _row_flags(table):
    return np.array([np.asarray(f).all() for f in table.main["FLAG"]])


@needs_ext
def test_whole_slots_flagged_equal_rows_deleted_and_recover_antennas():
    rng = np.random.default_rng(SEED)
    slots = 1000.0 + 60.0 * np.arange(8)
    times = 1000.0 + 8.0 * np.arange(55)  # data between and beyond the slots
    data, flag, t, a1, a2, freq = _visibilities(rng, times)
    fl = np.zeros((len(slots), NANT, 1, 2), bool)
    fl[0, 1] = True  # the first slot
    fl[3, 2] = True  # a middle slot
    fl[7, 3] = True  # the last slot
    fl[2:6, 4] = True  # four in a row
    fl[:, 5] = True  # every slot
    g = _g(slots, fl, rng)
    full = _row_flags(g)
    got, gflag = cal_apply.apply(data, flag, t, a1, a2, freq, [g], interp="linearvalid")
    want, wflag = cal_apply.apply(
        data, flag, t, a1, a2, freq, [_without(g, full)], nant=NANT
    )
    assert got.tobytes() == want.tobytes()
    assert np.array_equal(gflag, wflag)
    # Only antenna 5 (no unflagged slot) gains flags; `linear` loses more.
    _, lflag = cal_apply.apply(data, flag, t, a1, a2, freq, [g], interp="linear")
    new = gflag & ~flag
    has5 = (a1 == 5) | (a2 == 5)
    assert not new[~has5].any() and new[has5].any()
    lost = lflag & ~flag
    for ant in (1, 2, 3, 4):
        assert lost[((a1 == ant) | (a2 == ant)) & ~has5].any()


@needs_ext
def test_linearvalid_is_linear_without_flags():
    rng = np.random.default_rng(SEED + 1)
    slots = 1000.0 + 60.0 * np.arange(5)
    times = 990.0 + 7.0 * np.arange(50)
    data, flag, t, a1, a2, freq = _visibilities(rng, times)
    g = _g(slots, np.zeros((len(slots), NANT, 1, 2), bool), rng)
    a = cal_apply.apply(data, flag, t, a1, a2, freq, [g], interp="linear")
    b = cal_apply.apply(data, flag, t, a1, a2, freq, [g], interp="linearvalid")
    assert a[0].tobytes() == b[0].tobytes()
    assert np.array_equal(a[1], b[1])


@needs_ext
def test_one_receptor_flag_matches_the_python_reference():
    """T_rec of the note (arm U): single-receptor flags have no CASA form;
    the kernel against `caltable.correct(time_interp='linearvalid')`, C4a's
    tolerance class (the reference tracks phase along the whole series and
    uses the older linear formula, so not bit for bit)."""
    rng = np.random.default_rng(SEED + 2)
    slots = 1000.0 + 60.0 * np.arange(6)
    times = 1000.0 + 8.0 * np.arange(40)
    data, flag, t, a1, a2, freq = _visibilities(rng, times)
    fl = np.zeros((len(slots), NANT, 1, 2), bool)
    fl[2, 1, 0, 0] = True  # antenna 1 X
    fl[0, 2, 0, 1] = True  # antenna 2 Y at the first slot
    fl[:, 3, 0, 0] = True  # antenna 3 X everywhere
    g = _g(slots, fl, rng)
    got, gflag = cal_apply.apply(data, flag, t, a1, a2, freq, [g], interp="linearvalid")
    ref, rflag = caltable.correct(
        data, flag, t, a1, a2, freq, [g], time_interp="linearvalid"
    )
    assert np.array_equal(gflag, rflag)
    # Antenna 3's X is flagged; antennas 1 and 2 keep every cell.
    x3 = ((a1 == 3)[:, None] & gflag[:, :, 0]) | ((a2 == 3)[:, None] & gflag[:, :, 0])
    assert x3[(a1 == 3) | (a2 == 3)].all()
    for ant in (1, 2):
        rows = ((a1 == ant) | (a2 == ant)) & ~((a1 == 3) | (a2 == 3))
        assert np.array_equal(gflag[rows], flag[rows])
    ok = ~gflag
    scale = np.abs(ref).max(axis=2, keepdims=True)
    err = np.abs(got.astype(np.complex128) - ref)
    assert np.all(
        (err <= 1e-6 * np.abs(ref))
        | (err <= 64 * np.finfo(np.float32).eps * scale)
        | ~ok
    )


def test_python_reference_without_flags_is_linear():
    rng = np.random.default_rng(SEED + 3)
    times = 1000.0 + 60.0 * np.arange(5)
    vals = rng.standard_normal((5, 3, 2, 2)).astype(np.float32)
    flags = np.zeros((5, 3, 2), bool)
    at = 990.0 + 13.0 * np.arange(30)
    a = caltable._interpolate(times, vals, flags, at, "linear")
    b = caltable._interpolate(times, vals, flags, at, "linearvalid")
    assert np.array_equal(a[0], b[0]) and np.array_equal(a[1], b[1])
    flags[1, 0, 0] = True
    v, f = caltable._interpolate(times, vals, flags, at, "linearvalid")
    assert not f.any()
    lin = caltable._interpolate(
        np.delete(times, 1), np.delete(vals, 1, 0), np.delete(flags, 1, 0), at, "linear"
    )
    assert np.array_equal(v[:, 0, 0], lin[0][:, 0, 0])
