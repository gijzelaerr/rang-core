# SPDX-License-Identifier: MIT
"""Byte-identity and call-count tests for `calib-prepack`:

1. `_Field` (`snel.cal_gain`) and `_PolField` (`snel.cal_pol`) pre-pack lower
   (data-correcting) and upper (model-corrupting) `cal_apply` tables once per
   field solve instead of re-running `cal_apply.pack` (`table.column(...)` +
   `table.params` / `table.flags` `np.stack`) on every read block and channel
   chunk.
2. On 2-D per-row `SIGMA`, `prepare` scales `per_row` by `calwt` (`float32`)
   before calling `over_channels` once, avoiding the first 3-D `(row, chan, 4)`
   allocation and the 3-D `weights * f[:, None, :]` multiply.
"""

import numpy as np
import pytest
from snel import (
    cal_apply,
    cal_bandpass,
    cal_delay,
    cal_gain,
    cal_pol,
    core_ms,
    core_ms_write,
)
from test_e2_average_time import budget, cal_ms, pol_ms, unit  # noqa: F401

POL = (1.0, 0.05, 0.08, 0.0)


def _same_bytes(got, want):
    assert got.dtype == want.dtype and got.shape == want.shape
    assert got.tobytes() == want.tobytes()


def _same_table(got, want):
    assert got.vis_cal == want.vis_cal
    assert got.main.keys() == want.main.keys()
    _same_bytes(got.params, want.params)
    _same_bytes(got.flags, want.flags)
    for col in ("TIME", "FIELD_ID", "SPECTRAL_WINDOW_ID", "ANTENNA1", "ANTENNA2"):
        _same_bytes(got.column(col), want.column(col))


def _old_field_prepare(fld, pos, c, chans=None):
    """Pre-`calib-prepack` `_Field.prepare` verbatim."""
    m = fld.meta
    data = c[fld.data_column]
    if fld.model is None:
        mdl = c[fld.model_column]
    else:
        mdl = cal_gain._model_rows(fld.model, pos, len(fld.rows))
        if chans is not None:
            mdl = np.asarray(mdl)[:, chans]
    flag = np.asarray(c["FLAG"], bool)
    if fld.tables:
        data, mdl, flag = cal_gain._pre_apply(
            data,
            mdl,
            flag,
            m["TIME"][pos],
            m["ANTENNA1"][pos],
            m["ANTENNA2"][pos],
            fld.freq,
            fld.tables,
            fld.interp,
            fld.nant,
            fld.field_id,
            solved=fld.solved,
            channels=chans,
        )
        weights, per_row = cal_gain.sigma_weights_rows(c[fld.sigma_column], data.shape)
        if fld.solve_calwt:
            f = fld._solve_calwt_rows(pos)
            weights = weights * f[:, None, :].astype(np.float32)
            if per_row is not None:
                per_row = per_row * f.astype(np.float32)
    else:
        weights, per_row = cal_gain._weights_rows(c, fld.weight_column, data.shape)
    row_w = cal_gain.row_weights(
        weights, flag, per_row=per_row, skip=fld.flag_row[pos] | fld.auto[pos]
    )
    if fld.model_divided:
        data, mdl, weights, flag = cal_gain.model_divided(data, mdl, weights, flag)
    return {
        "data": data,
        "model": mdl,
        "weights": weights,
        "flag": flag,
        "row_w": row_w,
    }


def _old_pol_prepare(fld, pos, c, chans=None):
    """Pre-`calib-prepack` `_PolField.prepare` verbatim."""
    m = fld.meta
    data = np.asarray(c[fld.data_column], np.complex64)
    if fld.model is None:
        mdl = c[fld.model_column]
    else:
        mdl = cal_gain._model_rows(fld.model, pos, len(fld.rows))
        if chans is not None:
            mdl = np.asarray(mdl)[:, chans]
    mdl = np.asarray(mdl, np.complex64)
    flag = np.asarray(c["FLAG"], bool)
    a1, a2 = m["ANTENNA1"][pos], m["ANTENNA2"][pos]
    angles = None
    if fld.table is not None:
        angles = cal_pol.table_angles(fld.table, m["TIME"][pos], a1, a2)
        mdl = cal_pol.rotate(mdl, *angles)
    if fld.tables:
        data, mdl, flag = cal_gain._pre_apply(
            data,
            mdl,
            flag,
            m["TIME"][pos],
            a1,
            a2,
            fld.freq,
            fld.tables,
            fld.interp,
            len(fld.names),
            fld.field_id,
            solved=fld.solved,
            channels=chans,
        )
        weights, per_row = cal_gain.sigma_weights_rows(c[fld.sigma_column], data.shape)
    elif fld.weight_column is None:
        weights = np.ones(data.shape, np.float32)
        per_row = np.ones((data.shape[0], data.shape[2]), np.float32)
    else:
        weights = np.asarray(c[fld.weight_column], np.float32)
        per_row = None
        if weights.ndim == 2:
            per_row = weights
            weights = np.broadcast_to(weights[:, None, :], data.shape)
    if fld.calwt and fld.tables:
        f = fld.calwt_factor(m["TIME"][pos], a1, a2)
        weights = weights * f[:, None, :].astype(np.float32)
        if per_row is not None:
            per_row = per_row * f.astype(np.float32)
    elif fld.solve_calwt and fld.tables:
        f = fld._solve_calwt_rows(pos, a1, a2)
        weights = weights * f[:, None, :].astype(np.float32)
        if per_row is not None:
            per_row = per_row * f.astype(np.float32)
    weights = np.ascontiguousarray(np.broadcast_to(weights, data.shape), np.float32)
    flag = np.ascontiguousarray(flag, bool)
    return {
        "data": np.ascontiguousarray(data, np.complex64),
        "model": np.ascontiguousarray(mdl, np.complex64),
        "weights": weights,
        "flag": flag,
        "row_w": cal_gain.row_weights(
            weights, flag, per_row=per_row, skip=fld.flag_row[pos]
        ),
        "angles": angles,
    }


@pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
def test_pre_apply_packed_matches_pre_apply_whole_and_sliced(cal_ms):  # noqa: F811
    k = cal_delay.gaincal(
        cal_ms, field_id=0, refant=0, model=unit(cal_ms, 0), weight_column="WEIGHT"
    )[0]
    g = cal_gain.gaincal(
        cal_ms,
        field_id=0,
        refant=0,
        minblperant=2,
        model=unit(cal_ms, 0),
        weight_column="WEIGHT",
        gaintable=[k],
    )[0]
    b = cal_bandpass.bandpass(
        cal_ms,
        field_id=0,
        refant=0,
        model=unit(cal_ms, 0),
        weight_column="WEIGHT",
        combine="scan",
        minblperant=2,
        gaintable=[k, g],
    )[0]
    with core_ms.open_table(cal_ms) as t:
        data = t.getcol("DATA")
        flag = t.getcol("FLAG")
        time, a1, a2 = (t.getcol(c) for c in ("TIME", "ANTENNA1", "ANTENNA2"))
    with core_ms.open_table(cal_ms / "SPECTRAL_WINDOW") as t:
        freq = np.ascontiguousarray(t.getcol("CHAN_FREQ")[0], np.float64)
    with core_ms.open_table(cal_ms / "ANTENNA") as t:
        nant = t.nrows
    rng = np.random.default_rng(20261216)
    mdl = (
        rng.normal(1.0, 0.2, data.shape) + 1j * rng.normal(0.0, 0.1, data.shape)
    ).astype(np.complex64)
    nchan = len(freq)

    for tables, solved, interp in (
        ([], "G", "linear"),
        ([k], "G", "linear"),
        ([b], "G", "nearest"),
        ([k, b], "G", ["linear", "linear,nearest"]),
        ([k, g], "B", "caracal"),
        ([k, g, b], "K", "linear"),
    ):
        packed = cal_gain._pack_pre_apply(tables, interp, nant, 0, solved)
        for chans in (
            None,
            slice(0, nchan),
            slice(0, 1),
            slice(2, 9),
            slice(nchan - 3, nchan),
        ):
            d_in = data if chans is None else data[:, chans]
            m_in = mdl if chans is None else mdl[:, chans]
            f_in = flag if chans is None else flag[:, chans]
            got_d, got_m, got_f = cal_gain._pre_apply_packed(
                d_in, m_in, f_in, time, a1, a2, freq, nant, packed, channels=chans
            )
            want_d, want_m, want_f = cal_gain._pre_apply(
                d_in,
                m_in,
                f_in,
                time,
                a1,
                a2,
                freq,
                tables,
                interp,
                nant,
                0,
                solved=solved,
                channels=chans,
            )
            _same_bytes(got_d, want_d)
            _same_bytes(got_m, want_m)
            _same_bytes(got_f, want_f)

    low_packed, _ = cal_gain._pack_pre_apply([k], "linear", nant, 0, "G")
    with pytest.raises(ValueError, match="unit-step"):
        cal_gain._apply_packed_terms(
            data[:, :3], flag[:, :3], time, a1, a2, freq, nant, low_packed,
            channels=slice(0, 4),
        )  # fmt: skip


@pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
@pytest.mark.parametrize("sigma_3d", [False, True])
@pytest.mark.parametrize("solve_calwt", [False, True])
def test_field_prepare_matches_old_path_and_calls_over_channels_once(
    cal_ms,  # noqa: F811
    monkeypatch,
    sigma_3d,
    solve_calwt,
):
    k = cal_delay.gaincal(
        cal_ms, field_id=0, refant=0, model=unit(cal_ms, 0), weight_column="WEIGHT"
    )[0]
    b = cal_bandpass.bandpass(
        cal_ms,
        field_id=0,
        refant=0,
        model=unit(cal_ms, 0),
        weight_column="WEIGHT",
        combine="scan",
        minblperant=2,
        gaintable=[k],
    )[0]
    with core_ms.open_table(cal_ms / "SPECTRAL_WINDOW") as t:
        freq = t.getcol("CHAN_FREQ")[0]
    with core_ms.open_table(cal_ms / "ANTENNA") as t:
        nant = t.nrows
    with core_ms.open_table(cal_ms) as t:
        rows = np.flatnonzero(t.getcol("FIELD_ID") == 0)
        raw_data = t.getcol_rows("DATA", rows)
        raw_flag = t.getcol_rows("FLAG", rows)

    fld = cal_gain._Field(
        cal_ms,
        rows,
        data_column="DATA",
        model=unit(cal_ms, 0),
        model_column="MODEL_DATA",
        weight_column="WEIGHT",
        sigma_column="SIGMA",
        tables=[k, b],
        interp="caracal",
        nant=nant,
        field_id=0,
        solved="G",
        freq=freq,
        uvrange=None,
        solve_calwt=solve_calwt,
    )
    rng = np.random.default_rng(7711)
    if sigma_3d:
        sig = rng.uniform(0.4, 2.5, raw_data.shape).astype(np.float32)
        sig[0, :, 0] = 0.0
        sig[1, 2, 3] = -1.0
    else:
        sig = rng.uniform(0.4, 2.5, (len(rows), 4)).astype(np.float32)
        sig[0, 0] = 0.0
        sig[1, 3] = -1.0

    orig_over = cal_gain.over_channels
    over_calls = []

    def spy_over(values, shape):
        over_calls.append(shape)
        return orig_over(values, shape)

    for chans in (None, slice(2, 11)):
        pos = np.arange(0, min(19, len(rows)))
        cols = {
            "DATA": raw_data[pos] if chans is None else raw_data[pos][:, chans],
            "FLAG": raw_flag[pos] if chans is None else raw_flag[pos][:, chans],
            "SIGMA": (
                (sig[pos] if chans is None else sig[pos][:, chans])
                if sigma_3d
                else sig[pos]
            ),
        }
        want = _old_field_prepare(fld, pos, cols, chans=chans)
        over_calls.clear()
        with monkeypatch.context() as m:
            m.setattr(cal_gain, "over_channels", spy_over)
            got = fld.prepare(pos, cols, chans=chans)
        assert len(over_calls) == (0 if sigma_3d else 1)
        for key in ("data", "model", "weights", "flag", "row_w"):
            _same_bytes(got[key], want[key])


@pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
@pytest.mark.parametrize("sigma_3d", [False, True])
@pytest.mark.parametrize("mode", ["none", "calwt", "solve_calwt"])
def test_pol_field_prepare_matches_old_path_and_calls_over_channels_once(
    pol_ms,  # noqa: F811
    monkeypatch,
    sigma_3d,
    mode,
):
    kw0 = {
        "field_id": 0,
        "refant": 0,
        "model": unit(pol_ms, 0),
        "weight_column": "WEIGHT",
    }
    k = cal_delay.gaincal(pol_ms, **kw0)[0]
    g = cal_gain.gaincal(pol_ms, minblperant=2, gaintable=[k], **kw0)[0]
    b = cal_bandpass.bandpass(
        pol_ms, combine="scan", minblperant=2, gaintable=[k, g], **kw0
    )[0]
    fld = cal_pol._PolField(
        pol_ms,
        field_id=1,
        scan=None,
        solint="inf",
        combine="scan",
        uvrange="",
        data_column="DATA",
        model_column="MODEL_DATA",
        model=unit(pol_ms, 1, POL),
        weight_column="WEIGHT",
        gaintable=[k, g, b],
        interp="caracal",
        parang=True,
        frame="casa",
        receptor_angle=None,
        solved="Xf",
        calwt=(mode == "calwt"),
        solve_calwt=(mode == "solve_calwt"),
    )
    with core_ms.open_table(pol_ms) as t:
        raw_data = t.getcol_rows("DATA", fld.rows)
        raw_flag = t.getcol_rows("FLAG", fld.rows)
    rng = np.random.default_rng(8822)
    if sigma_3d:
        sig = rng.uniform(0.4, 2.5, raw_data.shape).astype(np.float32)
        sig[0, :, 0] = 0.0
    else:
        sig = rng.uniform(0.4, 2.5, (len(fld.rows), 4)).astype(np.float32)
        sig[0, 0] = 0.0

    orig_over = cal_gain.over_channels
    over_calls = []

    def spy_over(values, shape):
        over_calls.append(shape)
        return orig_over(values, shape)

    for chans in (None, slice(3, 12)):
        pos = np.arange(0, min(17, len(fld.rows)))
        cols = {
            "DATA": raw_data[pos] if chans is None else raw_data[pos][:, chans],
            "FLAG": raw_flag[pos] if chans is None else raw_flag[pos][:, chans],
            fld.sigma_column: (
                (sig[pos] if chans is None else sig[pos][:, chans])
                if sigma_3d
                else sig[pos]
            ),
        }
        want = _old_pol_prepare(fld, pos, cols, chans=chans)
        over_calls.clear()
        with monkeypatch.context() as m:
            m.setattr(cal_gain, "over_channels", spy_over)
            got = fld.prepare(pos, cols, chans=chans)
        assert len(over_calls) == (0 if sigma_3d else 1)
        for key in ("data", "model", "weights", "flag", "row_w"):
            _same_bytes(got[key], want[key])


@pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
def test_multi_chunk_solves_pack_tables_once_per_field_and_match_reference(
    pol_ms,  # noqa: F811
    monkeypatch,
):
    kw0 = {
        "field_id": 0,
        "refant": 0,
        "model": unit(pol_ms, 0),
        "weight_column": "WEIGHT",
    }
    k = cal_delay.gaincal(pol_ms, **kw0)[0]
    g = cal_gain.gaincal(pol_ms, minblperant=2, gaintable=[k], **kw0)[0]
    b = cal_bandpass.bandpass(
        pol_ms, combine="scan", minblperant=2, gaintable=[k, g], **kw0
    )[0]
    kw1 = {
        "field_id": 1,
        "model": unit(pol_ms, 1, POL),
        "weight_column": "WEIGHT",
    }
    kc = cal_pol.kcross(pol_ms, combine="scan", gaintable=[k, g, b], **kw1)[0]

    tiny = budget(2_000, nrows=5)
    orig_pack = cal_apply.pack
    packs = []

    def spy_pack(*args, **kw):
        packs.append(len(args[0]))
        return orig_pack(*args, **kw)

    # 1. gaincal with lower=[K, B] and solve_calwt=True across many chunks:
    # 1 pack([K, B]) call for _Field._pre_packed_terms + 1 pack([B]) inside
    # calwt_scale memo (#543), independent of chunk count.
    packs.clear()
    with monkeypatch.context() as m:
        m.setattr(cal_apply, "pack", spy_pack)
        got_g = cal_gain.gaincal(
            pol_ms,
            solint="int",
            minblperant=2,
            gaintable=[k, b],
            solve_calwt=True,
            budget=tiny,
            **kw0,
        )[0]
    assert packs == [2, 1]
    want_g = cal_gain.gaincal(
        pol_ms,
        solint="int",
        minblperant=2,
        gaintable=[k, b],
        solve_calwt=True,
        **kw0,
    )[0]
    _same_table(got_g, want_g)

    # 1b. delaycal (K) with lower=[B] and upper=[G] across many chunks:
    # 1 pack([B]) + 1 pack([G]) = 2 pack calls total across all chunks.
    packs.clear()
    with monkeypatch.context() as m:
        m.setattr(cal_apply, "pack", spy_pack)
        got_k = cal_delay.gaincal(
            pol_ms, solint="int", gaintable=[b, g], budget=tiny, **kw0
        )[0]
    assert packs == [1, 1]
    want_k = cal_delay.gaincal(pol_ms, solint="int", gaintable=[b, g], **kw0)[0]
    _same_table(got_k, want_k)

    # 2. bandpass with sliced channel chunks + row blocks and lower=[K, G]:
    # 1 pack call total across all channel slices and row blocks.
    packs.clear()
    with monkeypatch.context() as m:
        m.setattr(cal_apply, "pack", spy_pack)
        got_b = cal_bandpass.bandpass(
            pol_ms,
            combine="scan",
            minblperant=2,
            gaintable=[k, g],
            budget=tiny,
            **kw0,
        )[0]
    assert len(packs) == 1
    _same_table(got_b, b)

    # 3. polcal xf with calwt=True across many chunks:
    # 1 pack call for _PolField._pre_packed_terms + 1 inside _calwt_amp memo (#543).
    packs.clear()
    with monkeypatch.context() as m:
        m.setattr(cal_apply, "pack", spy_pack)
        got_xf = cal_pol.xf(
            pol_ms,
            combine="scan",
            calwt=True,
            gaintable=[k, g, b, kc],
            budget=tiny,
            **kw1,
        )[0]
    assert len(packs) == 2
    want_xf = cal_pol.xf(
        pol_ms,
        combine="scan",
        calwt=True,
        gaintable=[k, g, b, kc],
        **kw1,
    )[0]
    _same_table(got_xf, want_xf)


@pytest.mark.parametrize("with_data", [True, False])
def test_accumulate_seen_in_core_matches_numpy_across_blocks_and_zero_weights(
    with_data,
):
    from snel import cal_chunks

    rng = np.random.default_rng(20261217)
    ntarget, nchan = 19, 7
    shape = (ntarget, nchan, 4)
    sw_core = np.zeros(shape)
    swd_core = np.zeros(shape, np.complex128) if with_data else None
    swm_core = np.zeros(shape, np.complex128)
    seen_core = np.zeros(shape, bool)

    sw_ref = np.zeros(shape)
    swd_ref = np.zeros(shape, np.complex128) if with_data else None
    swm_ref = np.zeros(shape, np.complex128)
    seen_ref = np.zeros(shape, bool)

    for k in range(5):
        nrow = 120 + 13 * k
        bshape = (nrow, nchan, 4)
        data = (
            (rng.normal(size=bshape) + 1j * rng.normal(size=bshape)).astype(
                np.complex64
            )
            if with_data
            else None
        )
        model = (rng.normal(size=bshape) + 1j * rng.normal(size=bshape)).astype(
            np.complex64
        )
        weights = rng.uniform(0.0, 2.0, bshape).astype(np.float32)
        # Force zero-weight unflagged samples (#537).
        weights[rng.random(bshape) < 0.25] = 0.0
        flag = rng.random(bshape) < 0.55
        skip = rng.random(nrow) < 0.2
        here = rng.integers(0, ntarget, nrow, dtype=np.int64)

        cal_chunks.accumulate(
            sw_core,
            swd_core,
            swm_core,
            data,
            model,
            weights,
            flag,
            skip,
            here,
            seen=seen_core,
        )
        cal_chunks.accumulate_numpy(
            sw_ref, swd_ref, swm_ref, data, model, weights, flag, skip, here
        )
        cal_chunks.accumulate_seen(seen_ref, flag, skip, here)

    _same_bytes(sw_core, sw_ref)
    if with_data:
        _same_bytes(swd_core, swd_ref)
    _same_bytes(swm_core, swm_ref)
    _same_bytes(seen_core, seen_ref)


@pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
def test_averaged_solves_whole_and_sliced_skip_python_accumulate_seen(
    pol_ms,  # noqa: F811
    monkeypatch,
):
    from snel import cal_chunks

    kw0 = {
        "field_id": 0,
        "refant": 0,
        "model": unit(pol_ms, 0),
        "weight_column": "WEIGHT",
    }
    k = cal_delay.gaincal(pol_ms, **kw0)[0]
    tiny = budget(1_200, nrows=5)
    seen_calls = []
    orig_seen = cal_chunks.accumulate_seen

    def spy_seen(*args, **kw):
        seen_calls.append(1)
        return orig_seen(*args, **kw)

    # Whole-band time-averaged solve (`_load_averaged`) and channel-sliced
    # time-averaged bandpass (`_load_averaged_sliced`): zero Python
    # `accumulate_seen` calls when the Rust extension runs.
    with monkeypatch.context() as m:
        m.setattr(cal_chunks, "accumulate_seen", spy_seen)
        got_g = cal_gain.gaincal(
            pol_ms,
            combine="scan",
            minblperant=2,
            average_time=True,
            gaintable=[k],
            budget=tiny,
            **kw0,
        )[0]
        got_b = cal_bandpass.bandpass(
            pol_ms,
            combine="scan",
            minblperant=2,
            average_time=True,
            gaintable=[k, got_g],
            budget=tiny,
            **kw0,
        )[0]
    assert seen_calls == []

    # Compare against the NumPy fallback (`accumulate_numpy` + `accumulate_seen`).
    def numpy_only(sw, swd, swm, data, model, weights, flag, skip, here, *, seen=None):
        cal_chunks.accumulate_numpy(
            sw, swd, swm, data, model, weights, flag, skip, here
        )
        if seen is not None:
            orig_seen(seen, flag, skip, here)

    with monkeypatch.context() as m:
        m.setattr(cal_chunks, "accumulate", numpy_only)
        want_g = cal_gain.gaincal(
            pol_ms,
            combine="scan",
            minblperant=2,
            average_time=True,
            gaintable=[k],
            budget=tiny,
            **kw0,
        )[0]
        want_b = cal_bandpass.bandpass(
            pol_ms,
            combine="scan",
            minblperant=2,
            average_time=True,
            gaintable=[k, want_g],
            budget=tiny,
            **kw0,
        )[0]
    _same_table(got_g, want_g)
    _same_table(got_b, want_b)
