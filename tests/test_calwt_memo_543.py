# SPDX-License-Identifier: MIT
"""Issue #543: `calwt` weight factors in `_PolField` (`calibrate.xf_calwt` and
`solve_calwt`) and `_Field` (`solve_calwt`) are evaluated once per unique field
`TIME` instead of once per read block and channel chunk, keeping every
prepared array and solved `CalTable` byte-identical to the per-block path."""

import hashlib
from pathlib import Path

import numpy as np
import pytest
from rang import (
    cal_apply,
    cal_bandpass,
    cal_delay,
    cal_gain,
    cal_pol,
    core_ms_write,
)
from rang.formats import caltable
from test_c2e_calibrate import calibrator_ms
from test_c6w_polwire import _with_feed
from test_xf_avg_fix import POL, cal_pol_budget, unit

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


@pytest.fixture(scope="module")
def time_varying_ms(tmp_path_factory):
    """Calibrator MS with time-varying G (`solint='int'`) and channel-flagged B."""
    pytest.importorskip("astropy")
    ms = _with_feed(
        calibrator_ms(tmp_path_factory.mktemp("memo543") / "m.ms", seed=543)
    )
    kw0 = {"field_id": 0, "refant": 0, "model": unit(ms, 0), "weight_column": "WEIGHT"}
    k = cal_delay.gaincal(ms, **kw0)[0]
    g = cal_gain.gaincal(
        ms, calmode="ap", gaintable=[k], solint="int", minblperant=2, **kw0
    )[0]
    b = cal_bandpass.bandpass(
        ms, gaintable=[k, g], combine="scan", minblperant=2, **kw0
    )[0]
    # Flag different channels per antenna/hand so channel-mean |B|^2 differs.
    b_flags = b.flags.copy()
    if b_flags.shape[1] >= 4:
        b_flags[0, 1:3, 0] = True
        b_flags[-1, 0, 1] = True
    b.main["FLAG"] = (
        [row for row in b_flags] if isinstance(b.main["FLAG"], list) else b_flags
    )
    return ms, [k, g, b]


def _table_digest(tbl, out_dir: Path) -> dict[str, str]:
    caltable.write(tbl, out_dir)
    return {
        p.relative_to(out_dir).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(out_dir.rglob("*"))
        if p.is_file()
    }


def _uncached_solve_calwt(self, pos, *extra):
    m = self.meta
    nant = len(self.names) if hasattr(self, "names") else self.nant
    return cal_gain.calwt_factor(
        self.tables,
        self.interp,
        self.solved,
        m["TIME"][pos],
        m["ANTENNA1"][pos],
        m["ANTENNA2"][pos],
        nant,
        self.field_id,
    )


def test_polfield_and_field_factors_are_bit_identical_on_subsets(time_varying_ms):
    ms, tables = time_varying_ms
    pf = cal_pol._PolField(
        ms,
        **cal_pol._load_defaults(
            {
                "field_id": 1,
                "solved": "Xf",
                "gaintable": tables,
                "weight_column": "WEIGHT",
                "calwt": True,
            }
        ),
    )
    m = pf.meta
    n = len(pf.rows)
    subsets = [
        np.arange(0, 0, dtype=np.int64),
        np.array([0], dtype=np.int64),
        np.arange(0, min(11, n)),
        np.arange(7, min(31, n)),
        np.arange(n - 1, -1, -3),
        np.arange(n),
    ]
    for pos in subsets:
        t, a1, a2 = m["TIME"][pos], m["ANTENNA1"][pos], m["ANTENNA2"][pos]
        got = pf.calwt_factor(t, a1, a2)
        want = pf._calwt_factor_uncached(t, a1, a2)
        assert np.array_equal(got, want)

    # Timestamps outside the field's own TIME grid fall back cleanly.
    ext_t = np.array([float(m["TIME"][0]) - 86400.0, float(m["TIME"][-1]) + 86400.0])
    ext_a1, ext_a2 = np.array([0, 1]), np.array([2, 3])
    assert np.array_equal(
        pf.calwt_factor(ext_t, ext_a1, ext_a2),
        pf._calwt_factor_uncached(ext_t, ext_a1, ext_a2),
    )

    # _Field (`solve_calwt`) and _PolField (`solve_calwt`) match per-block `calwt_factor`.
    k, _, b = tables
    gf = cal_gain._Field(
        ms,
        pf.rows,
        data_column="DATA",
        model=unit(ms, 1),
        model_column="MODEL_DATA",
        weight_column="WEIGHT",
        sigma_column="SIGMA",
        tables=[k, b],
        interp="linear",
        nant=4,
        field_id=1,
        solved="G",
        freq=pf.freq,
        uvrange="",
        solve_calwt=True,
    )
    pf_solve = cal_pol._PolField(
        ms,
        **cal_pol._load_defaults(
            {
                "field_id": 1,
                "solved": "Df",
                "gaintable": tables,
                "weight_column": "WEIGHT",
                "solve_calwt": True,
            }
        ),
    )
    for pos in subsets:
        assert np.array_equal(gf._solve_calwt_rows(pos), _uncached_solve_calwt(gf, pos))
        assert np.array_equal(
            pf_solve._solve_calwt_rows(pos, m["ANTENNA1"][pos], m["ANTENNA2"][pos]),
            _uncached_solve_calwt(pf_solve, pos),
        )


def test_solves_and_written_tables_are_byte_identical_and_evaluate_once(
    time_varying_ms, monkeypatch, tmp_path
):
    ms, tables = time_varying_ms
    k, g, b = tables
    kw0 = {"field_id": 0, "refant": 0, "model": unit(ms, 0), "weight_column": "WEIGHT"}
    kw1 = {
        "field_id": 1,
        "model": unit(ms, 1, POL),
        "weight_column": "WEIGHT",
        "gaintable": tables,
        "interp": "linear",
    }
    b_unavg = cal_pol_budget(1000, nrows=120)
    b_avg_ch = cal_pol_budget(200)
    b_avg_whole = cal_pol_budget(400)
    b_int = cal_pol_budget(1000, nrows=60)

    cases = [
        (
            "xf_chunked",
            "apply",
            lambda: cal_pol.xf(ms, combine="scan", calwt=True, budget=b_unavg, **kw1)[
                0
            ],
        ),
        (
            "xf_avg_chunked",
            "apply",
            lambda: cal_pol.xf(
                ms,
                combine="scan",
                calwt=True,
                average_time=True,
                budget=b_avg_ch,
                **kw1,
            )[0],
        ),
        (
            "g_chunked",
            "scale",
            lambda: cal_gain.gaincal(
                ms,
                calmode="ap",
                gaintable=[k, b],
                solve_calwt=True,
                minblperant=2,
                solint="int",
                budget=b_int,
                **kw0,
            )[0],
        ),
        (
            "g_avg_chunked",
            "scale",
            lambda: cal_gain.gaincal(
                ms,
                calmode="ap",
                gaintable=[k, b],
                solve_calwt=True,
                minblperant=2,
                combine="scan",
                average_time=True,
                budget=b_avg_whole,
                **kw0,
            )[0],
        ),
        (
            "k_avg_chunked",
            "scale",
            lambda: cal_delay.gaincal(
                ms,
                gaintable=[g, b],
                solve_calwt=True,
                combine="scan",
                average_time=True,
                budget=b_avg_whole,
                **kw0,
            )[0],
        ),
        (
            "kcross_avg_chunked",
            "scale",
            lambda: cal_pol.kcross(
                ms,
                refant=0,
                estimator="casa",
                solve_calwt=True,
                average_time=True,
                budget=b_avg_whole,
                **kw1,
            )[0],
        ),
        (
            "df_avg_chunked",
            "scale",
            lambda: cal_pol.df(
                ms,
                combine="scan",
                refant=0,
                minblperant=2,
                solve_calwt=True,
                average_time=True,
                budget=b_avg_ch,
                field_id=0,
                model=unit(ms, 0),
                weight_column="WEIGHT",
                gaintable=tables,
                interp="linear",
            )[0],
        ),
    ]

    orig_apply = cal_apply.apply
    orig_scale = cal_apply.calwt_scale

    for name, kind, run_solve in cases:
        counts = {"apply": 0, "scale": 0}

        def spy_apply(data, flag, time, a1, a2, *args, _c=counts, **kw):
            if kw.get("direction") == "corrupt" and np.array_equal(a1, a2):
                _c["apply"] += 1
            return orig_apply(data, flag, time, a1, a2, *args, **kw)

        def spy_scale(*args, _c=counts, **kw):
            _c["scale"] += 1
            return orig_scale(*args, **kw)

        with monkeypatch.context() as m:
            m.setattr(cal_apply, "apply", spy_apply)
            m.setattr(cal_apply, "calwt_scale", spy_scale)
            memo_tbl = run_solve()
        memo_calls = counts[kind]
        assert memo_calls == 1, f"{name}: expected 1 {kind} call, got {memo_calls}"

        counts["apply"] = counts["scale"] = 0
        with monkeypatch.context() as m:
            m.setattr(cal_apply, "apply", spy_apply)
            m.setattr(cal_apply, "calwt_scale", spy_scale)
            m.setattr(
                cal_pol._PolField,
                "calwt_factor",
                cal_pol._PolField._calwt_factor_uncached,
            )
            m.setattr(cal_gain._Field, "_solve_calwt_rows", _uncached_solve_calwt)
            m.setattr(cal_pol._PolField, "_solve_calwt_rows", _uncached_solve_calwt)
            ref_tbl = run_solve()
        ref_calls = counts[kind]
        assert ref_calls >= 10, f"{name}: uncached reference ran {ref_calls} calls"

        got_hash = _table_digest(memo_tbl, tmp_path / f"{name}-memo.cal")
        want_hash = _table_digest(ref_tbl, tmp_path / f"{name}-ref.cal")
        assert got_hash == want_hash, name


def test_teeth_perturbing_memoised_scale_moves_xf_and_g(time_varying_ms, monkeypatch):
    """Perturbing one timestamp's memoised amplitude changes the solved tables."""
    ms, tables = time_varying_ms
    k, _, b = tables
    kw0 = {"field_id": 0, "refant": 0, "model": unit(ms, 0), "weight_column": "WEIGHT"}
    kw1 = {
        "field_id": 1,
        "model": unit(ms, 1, POL),
        "weight_column": "WEIGHT",
        "gaintable": tables,
        "interp": "linear",
    }
    xf_ok = cal_pol.xf(ms, combine="scan", calwt=True, **kw1)[0]
    g_ok = cal_gain.gaincal(
        ms,
        calmode="ap",
        gaintable=[k, b],
        solve_calwt=True,
        minblperant=2,
        combine="scan",
        **kw0,
    )[0]

    orig_amp = cal_pol._PolField._calwt_amp
    orig_tt = cal_gain._calwt_time_table

    def bad_amp(self, ut):
        amp = orig_amp(self, ut)
        if amp is not None:
            amp = amp.copy()
            amp[0, 0, 0] *= 2.0
        return amp

    def bad_tt(*args, **kwargs):
        scale = orig_tt(*args, **kwargs)
        if scale is not None:
            scale = scale.copy()
            scale[0, 0, 0] *= 2.0
        return scale

    with monkeypatch.context() as m:
        m.setattr(cal_pol._PolField, "_calwt_amp", bad_amp)
        m.setattr(cal_gain, "_calwt_time_table", bad_tt)
        xf_bad = cal_pol.xf(ms, combine="scan", calwt=True, **kw1)[0]
        g_bad = cal_gain.gaincal(
            ms,
            calmode="ap",
            gaintable=[k, b],
            solve_calwt=True,
            minblperant=2,
            combine="scan",
            **kw0,
        )[0]

    assert not np.array_equal(xf_ok.params, xf_bad.params)
    assert not np.array_equal(g_ok.params, g_bad.params)
