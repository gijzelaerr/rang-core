# SPDX-License-Identifier: MIT
"""Issue #564: vectorised `return_inverse` baseline indexing and cached static
masks in `rang.core_flag.flag_rows`, plus single-pass sequential `block_rows`
MS reads and single-session `WriteBack` writes in `rang.solver_flags.flag_pass`,
with byte-identical outputs."""

import shutil

import numpy as np
import pytest
from rang import (
    cal_gain,
    core_chunks,
    core_flag,
    core_ms,
    core_ms_write,
    core_writeback,
    solver_flags,
)

needs_writer = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


def _reference_ubl_and_index(antenna1, antenna2):
    ubl = core_flag.unique_baselines(antenna1, antenna2)
    lookup = {(int(a1), int(a2)): b for b, (a1, a2) in enumerate(ubl)}
    idx = np.array(
        [lookup[(int(a1), int(a2))] for a1, a2 in zip(antenna1, antenna2)],
        dtype=np.uint32,
    )
    return ubl, idx


def test_unique_baselines_and_index_matches_dict_reference_and_caches_masks(
    monkeypatch,
):
    pytest.importorskip("rang._core")
    rng = np.random.default_rng(564)
    for nrow, nant in ((0, 4), (1, 4), (37, 6), (500, 14)):
        a1 = rng.integers(0, nant, size=nrow, dtype=np.int32)
        a2 = rng.integers(0, nant, size=nrow, dtype=np.int32)
        want_ubl, want_idx = _reference_ubl_and_index(a1, a2)
        got_ubl, got_idx = core_flag._unique_baselines_and_index(a1, a2)
        assert got_ubl.dtype == np.int32 and got_ubl.shape == want_ubl.shape
        assert got_idx.dtype == np.uint32 and got_idx.shape == want_idx.shape
        assert np.array_equal(got_ubl, want_ubl)
        assert np.array_equal(got_idx, want_idx)

    # `flag_rows` with `masks=None` produces identical flags/intensity/stages
    # to passing freshly loaded masks, while loading the `.npy` files at most
    # once across repeated calls.
    core_flag._cached_static_mask.cache_clear()
    core_flag._default_packed_masks.cache_clear()
    loads = []
    real_np_load = np.load

    def counting_load(path, *a, **kw):
        loads.append(str(path))
        return real_np_load(path, *a, **kw)

    monkeypatch.setattr(np, "load", counting_load)
    nant, ntime, nchan = 5, 8, 32
    pairs = [(i, j) for i in range(nant) for j in range(i, nant)]
    rng.shuffle(pairs)
    ant1 = np.array([p[0] for _ in range(ntime) for p in pairs], dtype=np.int32)
    ant2 = np.array([p[1] for _ in range(ntime) for p in pairs], dtype=np.int32)
    times = np.repeat(np.arange(ntime, dtype=np.float64) * 8.0, len(pairs))
    shape = (len(times), nchan, 4)
    data = (rng.standard_normal(shape) + 1j * rng.standard_normal(shape)).astype(
        np.complex64
    )
    data[3, 10, 0] += 40.0
    flags = rng.random(shape) < 0.05
    pos = rng.uniform(-1000.0, 1000.0, (nant, 3))
    chan_freq = np.linspace(1.2e9, 1.3e9, nchan)
    chan_width = np.full(nchan, chan_freq[1] - chan_freq[0])
    corr = np.array([9, 10, 11, 12], dtype=np.int32)
    strat_path = (
        core_flag.Path(core_flag.__file__).resolve().parent
        / "data"
        / "tricolour-default.yaml"
    )
    steps = core_flag.parse_strategy(strat_path.read_text(encoding="utf-8"))

    explicit_masks = [
        real_np_load(p, allow_pickle=False) for p in core_flag.static_mask_files()
    ]
    explicit = [
        np.ascontiguousarray(m["chans"][1][m["mask"][0]], dtype=np.float64)
        for m in explicit_masks
    ]

    r_cached_1 = core_flag.flag_rows(
        data, flags, ant1, ant2, times, pos, chan_freq, chan_width, corr, steps
    )
    assert len(loads) == len(core_flag.STATIC_MASK_FILES)
    r_cached_2 = core_flag.flag_rows(
        data, flags, ant1, ant2, times, pos, chan_freq, chan_width, corr, steps
    )
    # Second call hits the cache and performs zero `np.load` reads.
    assert len(loads) == len(core_flag.STATIC_MASK_FILES)

    r_explicit = core_flag.flag_rows(
        data,
        flags,
        ant1,
        ant2,
        times,
        pos,
        chan_freq,
        chan_width,
        corr,
        steps,
        masks=explicit,
    )
    for got in (r_cached_1, r_cached_2):
        assert np.array_equal(got["flags"], r_explicit["flags"])
        assert np.array_equal(got["ubl"], r_explicit["ubl"])
        assert np.array_equal(got["time_inv"], r_explicit["time_inv"])
        assert np.array_equal(
            got["intensity"].view(np.uint32), r_explicit["intensity"].view(np.uint32)
        )
        assert got["stages"].keys() == r_explicit["stages"].keys()
        for k in got["stages"]:
            assert np.array_equal(got["stages"][k], r_explicit["stages"][k])


def _flag_pass_reference(fld, tb, sol, cfg, write=None):
    """Pre-#564 per-interval `flag_pass` reference: reads each interval `t`
    separately and calls `write(rows, new)` once per interval."""
    s = solver_flags.settings(cfg)
    nchan = len(fld.freq)
    fb = solver_flags._freq_bins(sol, nchan)
    block_rows = max(1, solver_flags.BLOCK_CELLS // max(1, nchan * 4))
    tb = np.asarray(tb, np.int64)
    intervals = []
    totals = {"cells": 0, "input_flagged": 0, "added": 0}
    pending = []
    divided = fld.model_divided
    fld.model_divided = False
    try:
        with core_ms.open_table(fld.ms) as reader:
            for t in range(sol.gains.shape[0]):
                pos = np.flatnonzero(tb == t)
                if not len(pos):
                    continue
                gains = sol.gains[t : t + 1]
                gflags = sol.flags[t : t + 1]
                res_parts, flag_parts = [], []
                for s0 in range(0, len(pos), block_rows):
                    p = pos[s0 : s0 + block_rows]
                    cols = {
                        n: core_chunks.read_rows(reader, n, fld.rows[p])
                        for n in fld.cells
                    }
                    arr = fld.prepare(p, cols)
                    res, excl = solver_flags.residual_cells(
                        arr, fld, p, gains, gflags, fb
                    )
                    res_parts.append(res)
                    flag_parts.append(excl)
                new, counts = solver_flags.interval_flags(
                    fld,
                    pos,
                    np.concatenate(res_parts),
                    np.concatenate(flag_parts),
                    s,
                )
                if counts["added"]:
                    pending.append((fld.rows[pos], new))
                intervals.append({"interval": int(t), **counts})
                for k in totals:
                    totals[k] += counts[k]
    finally:
        fld.model_divided = divided
    if write is not None:
        for rows, new in pending:
            write(rows, new)
    return {**totals, "intervals": intervals}


@needs_writer
@pytest.mark.parametrize("block_cells", [2**28 // 100, 15 * 16 * 4])
def test_solver_flags_single_read_and_writeback_pass_equals_reference(
    tmp_path, monkeypatch, block_cells
):
    from rang import cal_fluxscale
    from test_c2e_calibrate import calibrator_ms

    base = calibrator_ms(tmp_path / "base.ms", seed=564)
    with core_ms.open_table(base) as t:
        a1, a2 = t.getcol("ANTENNA1"), t.getcol("ANTENNA2")
        field = t.getcol("FIELD_ID")
        flag = t.getcol("FLAG")
        flag_row = t.getcol("FLAG_ROW")
    rng = np.random.default_rng(5640)
    nant = int(max(a1.max(), a2.max())) + 1
    g = rng.uniform(0.9, 1.1, (nant, 2)) * np.exp(
        1j * rng.uniform(-0.5, 0.5, (nant, 2))
    )
    data = np.zeros(flag.shape, np.complex64)
    data[..., 0] = (g[a1, 0] * np.conj(g[a2, 0]))[:, None]
    data[..., 3] = (g[a1, 1] * np.conj(g[a2, 1]))[:, None]
    data += 1e-2 * (
        rng.standard_normal(data.shape) + 1j * rng.standard_normal(data.shape)
    )
    # Inject RFI in three distinct dumps/intervals so multiple intervals add flags.
    cal = np.flatnonzero((field == 0) & (a1 != a2) & ~flag_row)
    for r, c in ((cal[1], 2), (cal[len(cal) // 2], 7), (cal[-2], 11)):
        data[int(r), c, 0] += 4.0
    with core_ms_write.open_table(base, readonly=False) as t:
        t.putcol("DATA", data)

    ms_ref = tmp_path / "ref.ms"
    ms_new = tmp_path / "new.ms"
    shutil.copytree(base, ms_ref)
    shutil.copytree(base, ms_new)

    nrow_f, nchan = cal_fluxscale._field_rows(base, 0, 0)
    unit_model = cal_fluxscale.smodel_view(nrow_f, nchan)
    # Solve per-integration (`solint="int"`) so there are many intervals.
    _, sol, _ = cal_gain.gaincal(
        base,
        field_id=0,
        solint="int",
        calmode="ap",
        refant="m000",
        minblperant=2,
        model=unit_model,
        weight_column="WEIGHT",
    )
    assert sol.gains.shape[0] >= 3

    monkeypatch.setattr(solver_flags, "BLOCK_CELLS", block_cells)
    rows = np.flatnonzero(field == 0)
    with core_ms.open_table(base / "SPECTRAL_WINDOW") as sw:
        freq = np.asarray(sw.getcol("CHAN_FREQ")[0], np.float64)

    def make_fld(ms_path):
        return cal_gain._Field(
            ms_path,
            rows,
            data_column="DATA",
            model=unit_model,
            model_column="MODEL_DATA",
            weight_column="WEIGHT",
            sigma_column="SIGMA",
            tables=[],
            interp=[],
            nant=nant,
            field_id=0,
            solved="G",
            freq=freq,
            uvrange="",
        )

    fld_ref = make_fld(ms_ref)
    fld_new = make_fld(ms_new)
    tb, _ = cal_gain.solint_bins(
        fld_ref.meta["TIME"],
        fld_ref.meta["SCAN_NUMBER"],
        fld_ref.meta["FIELD_ID"],
        "int",
        "",
    )
    cfg = {
        "mode": "quartical",
        "sigma": 5.0,
        "global_sigma": 5.0,
        "persist": 3.0,
        "guard": 1.0,
        "min_cells": 0,
    }

    rec_ref = _flag_pass_reference(
        fld_ref,
        tb,
        sol,
        cfg,
        solver_flags.or_writer(ms_ref, flag_backup="rang_original", stage="calibrate"),
    )

    wb_sessions = []
    real_wb = core_writeback.WriteBack

    def counting_wb(*a, **kw):
        wb_sessions.append(1)
        return real_wb(*a, **kw)

    monkeypatch.setattr(core_writeback, "WriteBack", counting_wb)
    read_calls = []
    real_read_rows = core_chunks.read_rows

    def counting_read_rows(reader, name, r):
        read_calls.append((name, len(r)))
        return real_read_rows(reader, name, r)

    monkeypatch.setattr(core_chunks, "read_rows", counting_read_rows)

    rec_new = solver_flags.flag_pass(
        fld_new,
        tb,
        sol,
        cfg,
        solver_flags.or_writer(ms_new, flag_backup="rang_original", stage="calibrate"),
    )

    assert rec_new == rec_ref
    assert rec_new["added"] >= 3
    # At least 2 intervals added flags, yet `or_writer` opened only 1 WriteBack session!
    assert sum(1 for iv in rec_new["intervals"] if iv["added"]) >= 2
    assert len(wb_sessions) == 1
    block_rows = max(1, block_cells // max(1, nchan * 4))
    expected_blocks = (len(rows) + block_rows - 1) // block_rows
    assert len(read_calls) == expected_blocks * len(fld_new.cells)

    with core_ms.open_table(ms_ref) as t_ref, core_ms.open_table(ms_new) as t_new:
        assert np.array_equal(t_new.getcol("FLAG"), t_ref.getcol("FLAG"))
