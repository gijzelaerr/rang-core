# SPDX-License-Identifier: MIT
"""Issue #517: calibrate's per-block NumPy passes (`cal_gain.row_weights`,
`sigma_weights`, `model_divided`, the flag copies around the apply kernel)
without their whole-block temporaries. Each new path against main's, kept
in the module as the underscore reference, byte for byte: on arrays of the
band's widths (the test MS has 16 channels, where NumPy's order of
summation could hide a difference) and through the solves."""

import numpy as np
import pytest
from snel import cal_apply, cal_bandpass, cal_delay, cal_gain, cal_pol, core_ms_write
from test_e2_average_time import budget, cal_ms, pol_ms, unit  # noqa: F401

WIDTHS = (1, 7, 8, 9, 17, 129, 257, 1023, 1024, 4096)


def same(got, want):
    got = got if isinstance(got, tuple) else (got,)
    want = want if isinstance(want, tuple) else (want,)
    assert len(got) == len(want)
    for g, w in zip(got, want, strict=True):
        assert g.dtype == w.dtype and g.shape == w.shape
        assert g.tobytes() == w.tobytes()


def _flags(rng, shape):
    """Flags of several densities, with wholly flagged and wholly unflagged
    rows and a row with one unflagged channel."""
    flag = rng.random(shape) < rng.choice([0.0, 0.2, 0.9])
    if shape[0] > 3:
        flag[0] = True
        flag[1] = False
        flag[2] = True
        flag[2, shape[1] // 2] = False
    return flag


def _main_row_weights(weights, flag, per_row=None, skip=None):
    """Main's `row_weights` in the branch's signature."""
    if skip is not None:
        flag = np.asarray(flag, bool) | np.asarray(skip, bool)[:, None, None]
    return cal_gain._row_weights(weights, flag)


@pytest.mark.parametrize("nchan", WIDTHS)
def test_counted_row_weights_are_the_sums_bit_for_bit(nchan):
    """Weights that are the same in every channel of a row: the count of
    unflagged channels times the value is the float64 NumPy's sum gives,
    for values of every size and sign."""
    rng = np.random.default_rng(517 + nchan)
    for rows in (0, 1, 5, 64):
        v = rng.uniform(0.5, 2.0, (rows, 4)).astype(np.float32)
        if rows > 4:
            v[0] = [3.0e38, 1.0, 1.0, -3.0e38]  # near float32's largest
            v[1] = [1e-42, 0.0, 0.0, 1e-45]  # subnormal float32
            v[2] = [-1.5, 2.0, 2.0, 0.1]  # a negative weight
            v[3] = [0.0, 1.0, 1.0, 0.0]
            v[4] = np.float32(1) / np.float32(3)
        shape = (rows, nchan, 4)
        weights = cal_gain.over_channels(v, shape)
        for skip in (None, rng.random(rows) < 0.3):
            flag = _flags(rng, shape)
            counted = cal_gain._row_weights_counted(v, flag, skip)
            assert counted is not None
            want = _main_row_weights(weights, flag, skip=skip)
            same(counted, want)
            same(cal_gain.row_weights(weights, flag, per_row=v, skip=skip), want)
    # every channel flagged in a row of negative weights: +0.0, not -0.0
    v = np.full((2, 4), -2.0, np.float32)
    flag = np.ones((2, nchan, 4), bool)
    got = cal_gain.row_weights(cal_gain.over_channels(v, flag.shape), flag, per_row=v)
    assert not np.signbit(got).any()
    same(got, cal_gain._row_weights(cal_gain.over_channels(v, flag.shape), flag))


@pytest.mark.parametrize("bad", [np.nan, -np.nan, np.inf, -np.inf, -0.0])
def test_row_weights_not_counted_keep_the_sums_bits(bad):
    """A NaN, an infinity or a negative zero in a parallel hand, weights
    other than float32, flags other than bool: the sums themselves (in row
    blocks), NaN bits and zero signs included."""
    rng = np.random.default_rng(5170)
    for nchan in (17, 1024):
        shape = (40, nchan, 4)
        v = rng.uniform(0.5, 2.0, (40, 4)).astype(np.float32)
        v[7, 3] = bad
        v[9, 0] = bad
        v[11, 1] = bad  # a cross hand: not read
        flag = _flags(rng, shape)
        flag[9] = False
        weights = cal_gain._over_channels(v, shape)
        skip = rng.random(40) < 0.2
        assert cal_gain._row_weights_counted(v, flag, skip) is None
        with np.errstate(invalid="ignore"):
            want = _main_row_weights(weights, flag, skip=skip)
            same(cal_gain.row_weights(weights, flag, per_row=v, skip=skip), want)
    cross = np.ones((3, 4), np.float32)
    cross[:, 1:3] = bad
    assert cal_gain._row_weights_counted(cross, np.zeros((3, 5, 4), bool)) is not None
    ok = np.ones((3, 4), np.float32)
    f = np.zeros((3, 5, 4), bool)
    assert cal_gain._row_weights_counted(ok.astype(np.float64), f) is None
    assert cal_gain._row_weights_counted(ok, f.astype(np.uint8)) is None
    assert cal_gain._row_weights_counted(ok, f[:, :, :1]) is None
    assert cal_gain._row_weights_counted(ok[:, :2], f[:, :, :2]) is None


@pytest.mark.parametrize("nchan", WIDTHS)
def test_row_weights_in_row_blocks_are_the_whole_array_bit_for_bit(nchan, monkeypatch):
    rng = np.random.default_rng(1517 + nchan)
    for rows in (0, 1, 3, 33):
        shape = (rows, nchan, 4)
        weights = rng.uniform(0.0, 3.0, shape).astype(np.float32)
        if rows > 2:
            weights[1, nchan // 2, 0] = np.nan
            weights[2, 0, 3] = np.inf
            weights[2, -1, 3] = -np.inf
        flag = _flags(rng, shape)
        skip = rng.random(rows) < 0.3
        with np.errstate(invalid="ignore"):
            want = _main_row_weights(weights, flag, skip=skip)
            for cells in (1, nchan, 3 * nchan, 5 * nchan + 1, 1 << 14, 1 << 30):
                monkeypatch.setattr(cal_gain, "ROW_BLOCK_CELLS", cells)
                same(cal_gain.row_weights(weights, flag, skip=skip), want)
                same(cal_gain.row_weights(weights, flag | skip[:, None, None]), want)
            # broadcast and non-contiguous inputs, float64 weights
            monkeypatch.setattr(cal_gain, "ROW_BLOCK_CELLS", 2 * nchan)
            per_row = weights[:, :1, :]
            same(
                cal_gain.row_weights(per_row, flag),
                cal_gain._row_weights(per_row, flag),
            )
            same(
                cal_gain.row_weights(weights[::-1], flag[::-1]),
                cal_gain._row_weights(weights[::-1], flag[::-1]),
            )
            w64 = weights.astype(np.float64) / 3
            same(cal_gain.row_weights(w64, flag), cal_gain._row_weights(w64, flag))


def test_over_channels_is_the_broadcast_copy_bit_for_bit():
    rng = np.random.default_rng(2517)
    for rows, nchan in ((0, 5), (1, 1), (3, 0), (7, 17), (64, 1024)):
        for dtype, ncorr in ((np.float32, 4), (np.float64, 2), (np.float32, 2),
                             (np.float64, 4), (np.float32, 1)):  # fmt: skip
            v = rng.normal(size=(rows, ncorr)).astype(dtype)
            if rows:
                v[0, 0] = np.nan
                v[-1, -1] = -0.0
                # a NaN with a payload: moved, not recomputed
                v.view(np.uint32 if dtype is np.float32 else np.uint64)[0, -1] |= 0x1234
            shape = (rows, nchan, ncorr)
            got = cal_gain.over_channels(v, shape)
            same(got, cal_gain._over_channels(v, shape))
            assert got.flags.writeable and got.flags.c_contiguous and got.base is None
            # a non-contiguous input takes main's path
            wide = np.repeat(v, 2, axis=1)[:, ::2]
            same(cal_gain.over_channels(wide, shape), cal_gain._over_channels(v, shape))
    sigma = rng.uniform(0.5, 2.0, (9, 4))
    sigma[1, 2] = 0.0
    sigma[2, 0] = -1.0
    full, per_row = cal_gain.sigma_weights_rows(sigma, (9, 33, 4))
    same(full, cal_gain._over_channels(per_row, (9, 33, 4)))
    same(full, cal_gain.sigma_weights(sigma, (9, 33, 4)))
    with np.errstate(divide="ignore"):
        want = np.where(sigma > 0, 1.0 / sigma**2, 0.0).astype(np.float32)
    same(per_row, want)
    spectrum = rng.uniform(0.5, 2.0, (9, 33, 4))
    full, per_row = cal_gain.sigma_weights_rows(spectrum, (9, 33, 4))
    assert per_row is None
    same(full, (1.0 / spectrum**2).astype(np.float32))


def _divide_case(rng, shape):
    data = (rng.normal(size=shape) + 1j * rng.normal(size=shape)).astype(np.complex64)
    model = (rng.normal(size=shape) + 1j * rng.normal(size=shape)).astype(np.complex64)
    weights = rng.uniform(0.0, 3.0, shape).astype(np.float32)
    flag = rng.random(shape) < 0.3
    n = data.size
    if n >= 64:
        flat = lambda a: a.reshape(-1)
        idx = rng.choice(n, 24, replace=False)
        flat(model)[idx[:6]] = 0  # no model: flagged
        flat(model)[idx[6:8]] = np.nan
        flat(model)[idx[8:10]] = np.inf
        flat(model)[idx[10:12]] = 1e-30  # |M|^2 underflows in float32, not float64
        flat(data)[idx[12:14]] = np.nan
        flat(data)[idx[14:16]] = np.inf
        flat(weights)[idx[16:18]] = np.nan
        flat(weights)[idx[18:20]] = np.inf
        flat(flag)[idx[:24:2]] = False
    return data, model, weights, flag


@pytest.mark.parametrize(
    "shape",
    [(0, 16, 4), (1, 1, 4), (5, 17, 4), (37, 129, 4), (9, 1024, 4), (6, 33, 2)],
)
def test_model_divided_in_row_blocks_is_the_whole_array_bit_for_bit(shape, monkeypatch):
    rng = np.random.default_rng(3517 + shape[0] + shape[1])
    if shape[2] < 4:  # the parallel hands are correlations 0 and 3
        with pytest.raises(IndexError):
            cal_gain.model_divided(*_divide_case(rng, shape))
        return
    case = _divide_case(rng, shape)
    kept = [a.copy() for a in case]
    with np.errstate(all="ignore"):
        want = cal_gain._model_divided(*case)
        for cells in (1, shape[1], 3 * shape[1] + 1, 1 << 14, 1 << 30):
            monkeypatch.setattr(cal_gain, "ROW_BLOCK_CELLS", cells)
            got = cal_gain.model_divided(*case)
            same(got, want)
            assert all(g.flags.writeable and g.base is None for g in got)
        # the inputs are not written
        same(tuple(case), tuple(kept))
        # broadcast inputs: one model and weight per correlation, one flag
        monkeypatch.setattr(cal_gain, "ROW_BLOCK_CELLS", 2 * shape[1])
        data = case[0]
        args = (data, case[1][:1, :1], case[2][:, :1], case[3][:, :, :1])
        same(cal_gain.model_divided(*args), cal_gain._model_divided(*args))
        args = (data[::-1], case[1][::-1], case[2][::-1], case[3][::-1])
        same(cal_gain.model_divided(*args), cal_gain._model_divided(*args))


class _MainApply:
    """The extension with main's flag handling around `cal_apply`: the
    kernel reads a uint8 copy of the flags and writes a uint8 array, which
    is then copied to bool. Records what `snel.cal_apply.apply` passed."""

    def __init__(self, ext, seen):
        self._ext, self._seen = ext, seen

    def __getattr__(self, name):
        return getattr(self._ext, name)

    def cal_apply(self, data, flag, *rest):
        *middle, out, out_flag, first = rest
        self._seen.append((flag.dtype, out_flag.dtype, out_flag.base is not None))
        flag_in = np.array(flag, np.uint8)
        got = np.full(out_flag.shape, 255, np.uint8)
        self._ext.cal_apply(data, flag_in, *middle, out, got, first)
        # every byte written, 0 or 1, and the input flags kept (`_pre_apply`
        # takes the returned flags without OR-ing the input again)
        assert got.max(initial=0) <= 1
        assert np.array_equal(got | flag_in, got)
        out_flag[...] = got.astype(bool)


def _solves(cal_ms, pol_ms):  # noqa: F811
    """K, G and Gpol (`_Field`), Kcross, Xf and Df (`_PolField`), with unit
    weights, WEIGHT and SIGMA (pre-applied tables), whole and in chunks."""
    out = {}
    k0 = cal_delay.gaincal(cal_ms, field_id=0, refant=0, model=unit(cal_ms, 0),
                           weight_column="WEIGHT")  # fmt: skip
    out["K"] = k0[0]
    out["K-unit"] = cal_delay.gaincal(cal_ms, field_id=0, refant=0,
                                      model=unit(cal_ms, 0), weight_column=None)[0]  # fmt: skip
    out["K-avg"] = cal_delay.gaincal(cal_ms, field_id=0, refant=0, solint="int",
                                     model=unit(cal_ms, 0), weight_column="WEIGHT",
                                     average_time=True)[0]  # fmt: skip
    g = {"field_id": 0, "solint": "int", "refant": 0, "minblperant": 2,
         "model": unit(cal_ms, 0), "weight_column": "WEIGHT"}  # fmt: skip
    out["G-plain"] = cal_gain.gaincal(cal_ms, **g)[0]
    out["G-unit"] = cal_gain.gaincal(cal_ms, **dict(g, weight_column=None))[0]
    for name, extra in (
        ("G", {}),
        ("G-avg", {"average_time": True, "average_freq": True}),
        ("G-chunks", {"average_freq": True, "budget": budget(1600)}),
        ("Gp", {"calmode": "p", "average_time": True}),
        ("Gp-casa", {"calmode": "p", "average_freq": True, "casa_phase_weights": True}),
    ):
        out[name] = cal_gain.gaincal(cal_ms, gaintable=[k0[0]], **g, **extra)[0]
    # CASA's calwt factor (B's and G's amplitudes) on the weights: the same
    # float32 product on the per-row values.
    b0 = cal_bandpass.bandpass(cal_ms, field_id=0, refant=0, minblperant=2,
                               gaintable=[k0[0]], model=unit(cal_ms, 0),
                               combine="scan", weight_column="WEIGHT")[0]  # fmt: skip
    for name, extra in (("G-calwt", {}), ("G-calwt-avg", {"average_time": True})):
        out[name] = cal_gain.gaincal(cal_ms, gaintable=[k0[0], b0], solve_calwt=True,
                                     **g, **extra)[0]  # fmt: skip
    k = cal_delay.gaincal(pol_ms, field_id=0, refant=0, model=unit(pol_ms, 0),
                          weight_column="WEIGHT")  # fmt: skip
    polarised = unit(pol_ms, 1, (1.0, 0.05, 0.08, 0.0))
    bp = cal_bandpass.bandpass(pol_ms, field_id=0, refant=0, minblperant=2,
                               gaintable=[k[0]], model=unit(pol_ms, 0),
                               combine="scan", weight_column="WEIGHT")[0]  # fmt: skip
    wt = {"field_id": 1, "gaintable": [k[0], bp], "model": polarised,
          "weight_column": "WEIGHT", "average_time": True}  # fmt: skip
    out["Gpol-calwt"] = cal_pol.gpol(pol_ms, refant=0, minblperant=2, solint="int",
                                     minsnr=0.0, solve_calwt=True, **wt)[0]  # fmt: skip
    out["Kcross-calwt"] = cal_pol.kcross(pol_ms, solint="int", solve_calwt=True, **wt)[
        0
    ]
    out["Xf-calwt"] = cal_pol.xf(pol_ms, combine="scan", calwt=True, **wt)[0]
    out["Df-calwt"] = cal_pol.df(pol_ms, minblperant=2, minsnr=0.0, combine="scan",
                                 solve_calwt=True, **wt)[0]  # fmt: skip
    gk = {"field_id": 1, "gaintable": [k[0]], "weight_column": "WEIGHT", "refant": 0,
          "minblperant": 2, "solint": "int", "minsnr": 0.0, "model": polarised}  # fmt: skip
    out["Gpol"] = cal_pol.gpol(pol_ms, **gk)[0]
    for name, extra in (
        ("Gpol-casa", {"average_freq": True}),
        ("Gpol-casa-avg", {"average_time": True, "average_freq": True}),
        ("Gpol-casa-chunks", {"average_freq": True, "budget": budget(1600)}),
    ):
        out[name] = cal_pol.gpol(pol_ms, casa_phase_weights=True, **gk, **extra)[0]
    common = {"field_id": 1, "gaintable": [k[0]], "model": polarised,
              "weight_column": "WEIGHT"}  # fmt: skip
    for b in (None, budget(2400)):
        out[f"Kcross-{b is None}"] = cal_pol.kcross(
            pol_ms, solint="int", average_time=True, budget=b, **common
        )[0]
        out[f"Xf-{b is None}"] = cal_pol.xf(
            pol_ms, combine="scan", average_time=True, budget=b, **common
        )[0]
        out[f"Df-{b is None}"] = cal_pol.df(
            pol_ms, minblperant=2, minsnr=0.0, combine="scan", average_time=True,
            budget=b, **common,
        )[0]  # fmt: skip
    out["Kcross-none"] = cal_pol.kcross(
        pol_ms, field_id=1, model=polarised, weight_column="WEIGHT"
    )[0]
    out["Kcross-unit"] = cal_pol.kcross(
        pol_ms, field_id=1, model=polarised, weight_column=None
    )[0]
    return {
        name: {
            key: np.asarray(t.main[key]).tobytes()
            for key in t.main
            if key
            in ("CPARAM", "FPARAM", "FLAG", "PARAMERR", "SNR", "TIME", "INTERVAL")
        }
        for name, t in out.items()
    }


@pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
def test_the_solves_equal_mains_path(cal_ms, pol_ms, monkeypatch):  # noqa: F811
    """Every solve's table with the new passes equals the one with main's:
    the sums of the weights (not the counts), the broadcast copy, the
    division of whole arrays, the flag copies around the apply kernel."""
    counted, summed, divided, seen, scaled = [], [], [], [], []
    sums, factor = cal_gain.row_weights, cal_gain.calwt_factor
    pol_factor = cal_pol._PolField.calwt_factor
    count = cal_gain._row_weights_counted
    blocked = cal_gain._row_weights_blocked
    divide = cal_gain.model_divided

    def watch_count(*args):
        got = count(*args)
        counted.append(got is not None)
        return got

    def checked(weights, flag, per_row=None, skip=None):
        """Every call's result against main's sums of the weights it got:
        `prepare`'s per-row values are those of its weights, calwt factors
        included."""
        got = sums(weights, flag, per_row=per_row, skip=skip)
        same(got, _main_row_weights(weights, flag, skip=skip))
        return got

    def watch_factor(*args, **kw):
        scaled.append("solve_calwt")
        return factor(*args, **kw)

    def watch_pol_factor(self, *args):
        scaled.append("calwt")
        return pol_factor(self, *args)

    def watch_blocked(*args):
        summed.append(np.shape(args[0]))
        return blocked(*args)

    def watch_divide(*args):
        divided.append(np.shape(args[0]))
        return divide(*args)

    # Small blocks, so that every array is cut into several.
    monkeypatch.setattr(cal_gain, "ROW_BLOCK_CELLS", 16 * 7)
    monkeypatch.setattr(cal_gain, "_row_weights_counted", watch_count)
    monkeypatch.setattr(cal_gain, "_row_weights_blocked", watch_blocked)
    monkeypatch.setattr(cal_gain, "model_divided", watch_divide)
    ext = cal_apply.extension()
    with monkeypatch.context() as m:
        m.setattr(cal_apply, "extension", lambda: _MainApply(ext, seen))
        m.setattr(cal_gain, "row_weights", checked)
        m.setattr(cal_gain, "calwt_factor", watch_factor)
        m.setattr(cal_pol._PolField, "calwt_factor", watch_pol_factor)
        new = _solves(cal_ms, pol_ms)
    # The new paths ran: weights known per row were counted (every
    # `prepare` of these solves), the division took blocks, and the kernel
    # read and wrote the bool arrays themselves.
    assert counted and all(counted)
    assert {"solve_calwt", "calwt"} <= set(scaled)  # with calwt factors too
    assert divided and max(shape[0] for shape in divided) > 7
    assert seen and all(
        fin == np.uint8 and fout == np.uint8 and view for fin, fout, view in seen
    )
    with monkeypatch.context() as m:
        m.setattr(cal_gain, "row_weights", _main_row_weights)
        m.setattr(cal_gain, "over_channels", cal_gain._over_channels)
        m.setattr(cal_gain, "model_divided", cal_gain._model_divided)
        m.setattr(cal_apply, "extension", lambda: _MainApply(ext, []))
        old = _solves(cal_ms, pol_ms)
    assert sorted(new) == sorted(old)
    for name in new:
        assert new[name] == old[name], name
    # The counts against the sums once more, on the sums' own path.
    with monkeypatch.context() as m:
        m.setattr(cal_gain, "_row_weights_counted", lambda *args: None)
        assert _solves(cal_ms, pol_ms) == old
    assert summed


def test_apply_takes_and_returns_bool_flags_without_copies(cal_ms):  # noqa: F811
    """`cal_apply.apply` on a contiguous bool array (a view for the kernel)
    equals the same flags given as a broadcast or non-contiguous array (a
    uint8 copy, main's way); the returned flags are a bool array of 0 and 1
    that holds the input flags."""
    from snel import core_ms

    if not core_ms_write.has_creator():
        pytest.skip("extension built without the table writer")
    k = cal_delay.gaincal(cal_ms, field_id=0, refant=0, model=unit(cal_ms, 0),
                          weight_column="WEIGHT")[0]  # fmt: skip
    with core_ms.open_table(cal_ms) as t:
        rows = np.flatnonzero(t.getcol("FIELD_ID") == 0)[:200]
        cols = {n: np.asarray(t.getcol(n))[rows]
                for n in ("DATA", "FLAG", "TIME", "ANTENNA1", "ANTENNA2")}  # fmt: skip
    with core_ms.open_table(cal_ms / "SPECTRAL_WINDOW") as t:
        freq = np.asarray(t.getcol("CHAN_FREQ")[0], float)
    flag = np.ascontiguousarray(cols["FLAG"], bool)
    flag[::7, ::3] = True
    args = (cols["TIME"], cols["ANTENNA1"], cols["ANTENNA2"], freq, [k])
    for direction in ("correct", "corrupt"):
        got, f = cal_apply.apply(cols["DATA"], flag, *args, direction=direction)
        assert f.dtype == np.bool_ and f.view(np.uint8).max() <= 1
        assert f[flag].all()
        same(f, flag | f)
        doubled = np.repeat(flag, 2, axis=1)[:, ::2]  # not contiguous: copied
        assert not doubled.flags.c_contiguous
        want, wf = cal_apply.apply(cols["DATA"], doubled, *args, direction=direction)
        same((got, f), (want, wf))
        want, wf = cal_apply.apply(
            cols["DATA"], flag.astype(np.uint8), *args, direction=direction
        )
        same((got, f), (want, wf))
    none = np.zeros((), bool)  # broadcast
    got, f = cal_apply.apply(cols["DATA"], none, *args)
    want, wf = cal_apply.apply(cols["DATA"], np.zeros(flag.shape, bool), *args)
    same((got, f), (want, wf))
