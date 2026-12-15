"""Issue #533 (research/sp-phase-from-ap-533.md): Sp `phase_from: ap` takes the
phases of the Sa solve; off by default, the term and its stage hash as before."""

import numpy as np
import pytest
from rang import cal_selfcal, core_config
from test_c5_selfcal import make_ms, products


def _resolve(terms):
    return core_config.resolve({"version": 1, "selfcal": {"terms": terms}})


def test_the_key_is_sp_only_and_absent_when_not_given():
    config, errors = _resolve([{"type": "Sp", "phase_from": "ap"}, {"type": "Sa"}])
    assert errors == []
    first, second = config["selfcal"]["terms"]
    assert first["phase_from"] == "ap" and "phase_from" not in second
    plain, _ = _resolve([{"type": "Sp"}, {"type": "Sa"}])
    assert "phase_from" not in plain["selfcal"]["terms"][0]
    default, _ = core_config.resolve({"version": 1})
    assert core_config.stage_hash(plain, "selfcal") == core_config.stage_hash(
        default, "selfcal"
    )
    assert core_config.stage_hash(config, "selfcal") != core_config.stage_hash(
        default, "selfcal"
    )
    _, errors = _resolve([{"type": "Sa", "phase_from": "ap"}])
    assert ("selfcal.terms[0].phase_from", "not a key of a Sa term") in errors
    _, errors = _resolve([{"type": "Sp", "phase_from": "p"}])
    assert any(w == "selfcal.terms[0].phase_from" for w, _ in errors)


def test_the_phases_of_the_sa_solve(tmp_path):
    ms, g, row_block = make_ms(tmp_path / "x.ms", "pa")
    rows = np.arange(len(row_block))
    kw = {
        "rows": rows, "field_id": 0, "input_column": "DATA",
        "model_column": "MODEL_TRUE", "weight_column": "WEIGHT",
    }  # fmt: skip
    sa = cal_selfcal.solve(ms, {"name": "S", "type": "Sa", "solint": 3}, **kw)
    sp = cal_selfcal.solve(
        ms, {"name": "S", "type": "Sp", "solint": 3, "phase_from": "ap"}, **kw
    )
    assert sp.type == "Sp" and sp.settings["phase_from"] == "ap"
    assert np.allclose(np.abs(sp.gains), 1.0)
    assert np.allclose(sp.gains, sa.gains / np.abs(sa.gains))
    assert np.array_equal(sp.flags, sa.flags)
    assert sp.iterations == sa.iterations
    p, _ = products(sp.gains)
    pt, _ = products(g[:, :1])
    assert np.degrees(np.abs(np.angle(p[:, 0] / pt[:, 0]))).max() < 1e-3
    plain = cal_selfcal.solve(ms, {"name": "S", "type": "Sp", "solint": 3}, **kw)
    assert "phase_from" not in plain.settings
    with pytest.raises(ValueError, match="Sp terms only"):
        cal_selfcal.solve(
            ms, {"name": "S", "type": "Sa", "solint": 3, "phase_from": "ap"}, **kw
        )
