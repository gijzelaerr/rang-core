# SPDX-License-Identifier: MIT
"""`selfcal.solver_flags` (research/selfcal-madflags.md): CARACal's madmax as
QuartiCal 0.2.7's `mad_flags`, one pass after each Sd solve, OR-ed into FLAG
before the apply. Issue #436: the default `auto` runs it when every term is
Sd (CARACal's Fslope selfcal) and is off otherwise; where it is off (the
default Sp, Sa terms, or `mode: off`) the stage hash, the solve and its record
are those without the key."""

import copy

import numpy as np
import pytest
from rang import cal_selfcal, core_config, core_ms_write
from rang import core_pipeline as pipe
from rang import core_writeback as wb
from test_c5_selfcal import columns, make_ms

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(),
    reason="extension built without the table writer",
)

SD = {"name": "S", "type": "Sd", "solint": 3}
ON = {"mode": "quartical", "sigma": 10.0, "global_sigma": 10.0}


def _resolved(selfcal=None):
    raw = {
        "schema": "rang-config",
        "version": 1,
        "image": {"size": [64, 64], "scale": "10asec"},
    }
    if selfcal is not None:
        raw["selfcal"] = selfcal
    config, errors = core_config.resolve(raw)
    assert not errors, errors
    return config


def _without_key(config):
    before = copy.deepcopy(config)
    del before["selfcal"]["solver_flags"]
    return before


def test_default_is_auto_off_for_sp_sa_and_leaves_the_selfcal_hash():
    config = _resolved()  # the default terms: Sp, Sa
    assert config["selfcal"]["solver_flags"] == {
        "mode": "auto",
        "sigma": 10.0,
        "global_sigma": 10.0,
    }
    assert core_config.selfcal_solver_flags(config["selfcal"])["mode"] == "off"
    assert core_config.stage_hash(config, "selfcal") == core_config.stage_hash(
        _without_key(config), "selfcal"
    )
    # Sd then Sp (mixed, not measured) stays off under auto.
    mixed = _resolved({"rounds": 2, "terms": [{"type": "Sd"}, {"type": "Sp"}]})
    assert core_config.selfcal_solver_flags(mixed["selfcal"])["mode"] == "off"
    assert not [
        r for r in core_config.refusals(mixed, ["selfcal"]) if "solver_flags" in r.path
    ]


def test_default_is_on_for_sd_and_off_restores_the_old_hash():
    sd = {"terms": [{"type": "Sd", "solint": 120}]}
    auto = _resolved(sd)
    assert core_config.selfcal_solver_flags(auto["selfcal"]) == ON
    on = _resolved({**sd, "solver_flags": ON})
    off = _resolved({**sd, "solver_flags": {"mode": "off"}})
    # auto with Sd hashes as quartical (the same run) ...
    assert core_config.stage_hash(auto, "selfcal") == core_config.stage_hash(
        on, "selfcal"
    )
    # ... and mode off as the configuration had it before the key.
    assert core_config.stage_hash(off, "selfcal") == core_config.stage_hash(
        _without_key(off), "selfcal"
    )
    assert core_config.stage_hash(auto, "selfcal") != core_config.stage_hash(
        off, "selfcal"
    )
    for stage in ("flag", "calibrate", "apply", "image"):
        assert core_config.stage_hash(on, stage) == core_config.stage_hash(off, stage)
    assert not [
        r for r in core_config.refusals(auto, ["selfcal"]) if "solver_flags" in r.path
    ]
    bad = _resolved({**sd, "solver_flags": {"sigma": 0}})  # auto, on, bad sigma
    paths = [r.path for r in core_config.refusals(bad, ["selfcal"])]
    assert paths == ["selfcal.solver_flags.sigma"]


def test_refusals():
    sp = _resolved({"solver_flags": ON})  # the default terms: Sp, Sa
    paths = [r.path for r in core_config.refusals(sp, ["selfcal"])]
    assert "selfcal.solver_flags.mode" in paths
    bad = _resolved(
        {"terms": [{"type": "Sd", "solint": 120}], "solver_flags": {**ON, "sigma": 0}}
    )
    paths = [r.path for r in core_config.refusals(bad, ["selfcal"])]
    assert paths == ["selfcal.solver_flags.sigma"]
    ok = _resolved({"terms": [{"type": "Sd", "solint": 120}], "solver_flags": ON})
    assert not [
        r for r in core_config.refusals(ok, ["selfcal"]) if "solver_flags" in r.path
    ]
    _, errors = core_config.resolve(
        {
            "schema": "rang-config",
            "version": 1,
            "selfcal": {"solver_flags": {"mode": "rang"}},
        }
    )
    assert errors


def _spiked(tmp_path):
    ms, _, row_block = make_ms(tmp_path / "x.ms", "delay", noise=0.02)
    (data,) = columns(ms, "DATA")
    spikes = [(7, 2), (40, 5), (101, 0)]
    for r, c in spikes:
        data[r, c, (0, 3)] += 3.0
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("DATA", data)
    return ms, np.arange(len(row_block)), spikes


def _solve(ms, rows, **kw):
    return cal_selfcal.solve(
        ms, SD, rows=rows, field_id=0, input_column="DATA", model_column="MODEL_TRUE",
        weight_column="WEIGHT", **kw,
    )  # fmt: skip


def test_the_pass_finds_planted_spikes_and_leaves_the_gains(tmp_path):
    ms, rows, spikes = _spiked(tmp_path)
    off = _solve(ms, rows)
    assert off.new_flags is None and "solver_flags" not in off.settings
    on = _solve(ms, rows, solver_flags=ON)
    # One pass, no re-solve: the solution is the plain solve's.
    assert np.array_equal(on.gains, off.gains) and np.array_equal(on.flags, off.flags)
    got = {
        (int(r), int(c))
        for rr, new in on.new_flags
        for r, row in zip(rr, new)
        for c in np.flatnonzero(row)
    }
    assert set(spikes) <= got
    rec = on.settings["solver_flags"]
    assert rec["added"] == len(got) and rec["guard"] == 1.0 and rec["min_cells"] == 0
    assert rec["added"] < 0.01 * rec["cells"]
    # The stand-alone record path: an explicit off is the plain solve.
    again = _solve(ms, rows, solver_flags={**ON, "mode": "off"})
    assert again.new_flags is None and again.settings == off.settings
    with pytest.raises(ValueError, match="Sd terms only"):
        cal_selfcal.solve(
            ms, {"name": "S", "type": "Sa", "solint": 3}, rows=rows, field_id=0,
            input_column="DATA", model_column="MODEL_TRUE", weight_column="WEIGHT",
            solver_flags=ON,
        )  # fmt: skip


def test_or_flags_writes_every_correlation_before_the_apply(tmp_path):
    ms, rows, spikes = _spiked(tmp_path)
    sol = _solve(ms, rows, solver_flags=ON)
    with wb.WriteBack(ms, stage="test") as w:
        rec = pipe._or_flags(w, sol.new_flags)
        applied = cal_selfcal.apply(
            w, sol, input_column="DATA", output_column="CORRECTED_DATA"
        )
    (flag,) = columns(ms, "FLAG")
    for r, c in spikes:
        assert flag[r, c].all()
    added = sol.settings["solver_flags"]["added"]
    assert rec["cells_flagged_after"] - rec["cells_flagged_before"] == added
    assert int(flag.any(-1).sum()) == added
    assert applied["cells_flagged_before"] == applied["cells_flagged_after"]


def _cells(sol):
    return sorted(
        (int(r), int(c))
        for rr, new in sol.new_flags
        for r, row in zip(rr, new)
        for c in np.flatnonzero(row)
    )


@pytest.mark.parametrize(
    "chunked,kept,dead",
    [
        (False, True, False),
        (True, True, False),
        (True, False, False),
        (True, True, True),
    ],
)
def test_the_fold_is_the_separate_pass_cell_for_cell(
    tmp_path, monkeypatch, chunked, kept, dead
):
    """Issue #435: the flags computed in the Sd solve's last sweep (one
    chunk; several chunks through `replayed_kept`; several through
    `replayed`; an antenna flagged in the first scan, so flagged gains)
    equal the separate pass's, which read the data again, and the gains
    are the plain solve's."""
    from rang import cal_chunks, core_chunks
    from rang import solver_flags as _sf
    from test_c5_selfcal import NCHAN

    ms, rows, spikes = _spiked(tmp_path)
    if dead:
        flag, a1, a2, scan = columns(ms, "FLAG", "ANTENNA1", "ANTENNA2", "SCAN_NUMBER")
        flag[((a1 == 2) | (a2 == 2)) & (scan == scan.min())] = True
        with core_ms_write.open_table(ms, readonly=False) as t:
            t.putcol("FLAG", flag)
    if not kept:
        monkeypatch.setattr(cal_chunks, "KEPT_STATE_BYTES", 0)
    budget = None
    if chunked:  # chunks of 3 intervals of 15 rows
        budget = core_chunks.ChainBudget(
            chunk_bytes=core_chunks.CHAIN_ROW_BYTES * len(rows)
            + core_chunks.CELL_BYTES["chain"] * 15 * 3 * NCHAN * 4
        )
    kw = {"budget": budget}
    off = _solve(ms, rows, **kw)
    passes = []
    real = _sf.flag_pass
    monkeypatch.setattr(
        _sf, "flag_pass", lambda *a, **k: passes.append(1) or real(*a, **k)
    )
    calls = []
    call = cal_selfcal._Fold.__call__
    monkeypatch.setattr(
        cal_selfcal._Fold,
        "__call__",
        lambda self, chunk, *a: calls.append(chunk.t0) or call(self, chunk, *a),
    )
    folded = _solve(ms, rows, solver_flags=ON, **kw)
    assert not passes  # no second read
    assert len(calls) == len(set(calls)) and (len(calls) > 1) == chunked
    monkeypatch.setattr(cal_selfcal._Fold, "complete", lambda self: False)
    separate = _solve(ms, rows, solver_flags=ON, **kw)
    assert passes == [1]
    for sol in (folded, separate):
        assert np.array_equal(sol.gains, off.gains)
        assert np.array_equal(sol.flags, off.flags)
    assert _cells(folded) == _cells(separate)
    assert dead or set(spikes) <= set(_cells(folded))
    a, b = folded.settings["solver_flags"], separate.settings["solver_flags"]
    assert a.pop("folded") and not b.pop("folded")
    del a["seconds"], b["seconds"]
    assert a == b
    for (ra, na), (rb, nb) in zip(folded.new_flags, separate.new_flags, strict=True):
        assert np.array_equal(ra, rb) and np.array_equal(na, nb)
    if dead:
        assert off.flags[..., 2, :].any()  # flagged gains in the exclusions


def test_the_core_exclusions_are_the_numpy_ones():
    """Issue #435: `solver_flags._excluded`'s core route gives the cells of
    its numpy form, with NaN, infinite, +-0 and zero values, zero and NaN
    weights, flags in single correlations, FLAG_ROW and autocorrelations;
    other dtypes take the numpy form."""
    from types import SimpleNamespace

    from rang import solver_flags as _sf

    rng = np.random.default_rng(5)
    n, nchan = 40, 9
    shape = (n, nchan, 4)

    def cplx():
        v = (rng.standard_normal(shape) + 1j * rng.standard_normal(shape)).astype(
            np.complex64
        )
        pick = rng.random(shape)
        v[pick < 0.03] = np.nan
        v[(pick >= 0.03) & (pick < 0.05)] = complex(np.inf, 0)
        v[(pick >= 0.05) & (pick < 0.07)] = 0
        v[(pick >= 0.07) & (pick < 0.09)] = complex(-0.0, 0.0)
        v[(pick >= 0.09) & (pick < 0.11)] = complex(0.0, 1.0)
        v[(pick >= 0.11) & (pick < 0.13)] = complex(np.nan, 0.0)
        return v

    w = rng.random(shape).astype(np.float32)
    w[rng.random(shape) < 0.05] = 0
    w[rng.random(shape) < 0.05] = -0.0
    w[rng.random(shape) < 0.05] = np.nan
    arr = {
        "data": cplx(),
        "model": cplx(),
        "weights": w,
        "flag": rng.random(shape) < 0.05,
    }
    pos = np.arange(5, 5 + n)
    fld = SimpleNamespace(
        flag_row=rng.random(n + 10) < 0.1, auto=rng.random(n + 10) < 0.1
    )
    want = _sf._excluded_numpy(arr, fld, pos)
    assert 0 < want.sum() < want.size
    got = _sf._excluded(arr, fld, pos)
    assert got.dtype == bool and np.array_equal(got, want)
    # a view of contiguous rows takes the core route too
    sub = {k: v[3:17] for k, v in arr.items()}
    assert np.array_equal(
        _sf._excluded(sub, fld, pos[3:17]), _sf._excluded_numpy(sub, fld, pos[3:17])
    )
    wide = {**arr, "data": arr["data"].astype(np.complex128)}
    assert np.array_equal(_sf._excluded(wide, fld, pos), want)


@pytest.mark.parametrize(
    "block_cells,gap_cells",
    [(None, None), (40, 0), (200, 24), (1, None), (10**9, 10**9)],
)
def test_merged_or_flags_is_the_run_by_run_write(tmp_path, block_cells, gap_cells):
    """Issue #466: `_or_flags` merges the pending rows into blocks (bounded
    span, read across short gaps, the gap rows written back as read); FLAG
    and the counts are those of one read and write per contiguous run."""
    import shutil

    ms, _, _ = make_ms(tmp_path / "a.ms", "delay")
    rng = np.random.default_rng(466)
    (flag,) = columns(ms, "FLAG")
    nrow, nchan = flag.shape[:2]
    flag[rng.random(flag.shape[:2]) < 0.05] = True
    flag[3, 1, 2] = True  # one correlation only
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("FLAG", flag)
    other = tmp_path / "b.ms"
    shutil.copytree(ms, other)
    rows = rng.permutation(nrow)[: nrow // 3]
    rows = np.concatenate([rows, [0, nrow - 1]])
    rows = np.unique(rows)[rng.permutation(len(np.unique(rows)))]  # unsorted
    new = rng.random((len(rows), nchan)) < 0.2
    pending = [(rows[:5], new[:5]), (rows[:0], new[:0]), (rows[5:], new[5:])]
    with wb.WriteBack(ms, stage="test") as w:
        got = pipe._or_flags(w, pending, block_cells, gap_cells)
    with wb.WriteBack(other, stage="test") as w:
        want = pipe._or_flags_runs(w, pending)
    assert got == want
    (a,), (b,) = columns(ms, "FLAG"), columns(other, "FLAG")
    assert a.tobytes() == b.tobytes()
    assert want["cells_flagged_after"] > want["cells_flagged_before"]
    with wb.WriteBack(ms, stage="test") as w:
        assert pipe._or_flags(w, []) == {
            "cells_flagged_before": 0,
            "cells_flagged_after": 0,
        }


def test_or_flags_with_repeated_rows_is_the_run_by_run_write(tmp_path):
    import shutil

    ms, _, _ = make_ms(tmp_path / "a.ms", "delay")
    other = tmp_path / "b.ms"
    shutil.copytree(ms, other)
    nchan = columns(ms, "FLAG")[0].shape[1]
    one = np.zeros((2, nchan), bool)
    one[:, 0] = True
    two = np.zeros((1, nchan), bool)
    two[0, 1] = True
    pending = [(np.array([4, 5]), one), (np.array([5]), two)]
    with wb.WriteBack(ms, stage="test") as w:
        got = pipe._or_flags(w, pending)
    with wb.WriteBack(other, stage="test") as w:
        want = pipe._or_flags_runs(w, pending)
    assert got == want
    assert columns(ms, "FLAG")[0].tobytes() == columns(other, "FLAG")[0].tobytes()
