# SPDX-License-Identifier: MIT
"""`selfcal.solver_flags` (research/selfcal-madflags.md): CARACal's madmax as
QuartiCal 0.2.7's `mad_flags`, one pass after each Sd solve, OR-ed into FLAG
before the apply. Off by default: the stage hash, the solve and its record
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


def test_default_is_off_and_leaves_the_selfcal_hash():
    config = _resolved()
    assert config["selfcal"]["solver_flags"] == {
        "mode": "off",
        "sigma": 10.0,
        "global_sigma": 10.0,
    }
    before = copy.deepcopy(config)
    del before["selfcal"]["solver_flags"]
    assert core_config.stage_hash(config, "selfcal") == core_config.stage_hash(
        before, "selfcal"
    )
    on = _resolved({"terms": [{"type": "Sd", "solint": 120}], "solver_flags": ON})
    assert core_config.stage_hash(on, "selfcal") != core_config.stage_hash(
        config, "selfcal"
    )
    for stage in ("flag", "calibrate", "apply", "image"):
        assert core_config.stage_hash(on, stage) == core_config.stage_hash(
            config, stage
        )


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
