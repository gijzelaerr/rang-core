"""Issue #126: `minuvw_m` and `gain_clip` per selfcal term, the stage's keys
as defaults; byte-identical (and the same stage hash) when not given."""

import pytest
from rang import cal_selfcal, core_config, core_model, core_ms_write
from test_w2_commands import cli, make_ms, write_config

STAGES = "run: {stages: [flag, calibrate, apply, image, selfcal]}\n"


def _resolve(terms, **stage):
    return core_config.resolve({"version": 1, "selfcal": {"terms": terms, **stage}})


def test_terms_take_the_keys_and_omit_them_when_not_given():
    config, errors = _resolve(
        [{"type": "Sp", "minuvw_m": 100, "gain_clip": [0.8, 1.2]}, {"type": "Sa"}]
    )
    assert errors == []
    first, second = config["selfcal"]["terms"]
    assert first["minuvw_m"] == 100 and first["gain_clip"] == [0.8, 1.2]
    assert "minuvw_m" not in second and "gain_clip" not in second
    plain, _ = _resolve([{"type": "Sp"}, {"type": "Sa"}])
    default, _ = core_config.resolve({"version": 1})
    assert core_config.stage_hash(plain, "selfcal") == core_config.stage_hash(
        default, "selfcal"
    )
    _, errors = _resolve([{"type": "Sp", "gain_clip": [2.0, 1.0]}])
    assert (
        "selfcal.terms[0].gain_clip",
        "[low, high] with 0 <= low < high, or []",
    ) in errors
    _, errors = _resolve([{"type": "Sd", "minuvw_m": -1}])
    assert ("selfcal.terms[0].minuvw_m", "not negative") in errors


def test_a_term_key_reaches_the_solve_and_overrides_the_stage(tmp_path, monkeypatch):
    seen = []
    solve = cal_selfcal.solve

    def spy(*args, **kw):
        seen.append((args[1]["type"], kw["minuvw_m"], kw["gain_clip"]))
        return solve(*args, **kw)

    if not core_ms_write.has_creator():
        pytest.skip("extension built without the table writer")
    monkeypatch.setattr(cal_selfcal, "solve", spy)
    # the noise-only fixture images to an empty model (issue #502), which
    # skips the solve; solve against it anyway to see the keys it is given
    monkeypatch.setattr(core_model, "empty_model", lambda *a, **k: False)
    ms = make_ms(tmp_path / "x.ms")
    config = write_config(
        tmp_path,
        STAGES + "selfcal:\n  rounds: 2\n  minuvw_m: 10\n"
        "  terms: [{type: Sp, minuvw_m: 50, gain_clip: [0.7, 1.4]}, {type: Sa}]\n",
    )
    cli("run", config, ms)
    assert seen[0] == ("Sp", 50.0, [0.7, 1.4])
    assert seen[1] == ("Sa", 10.0, [0.5, 2.0])
