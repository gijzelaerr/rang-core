# SPDX-License-Identifier: MIT
"""Issue #553: `apply.target_flag.strategy` is checked by `config check`
and tracked as an input of the apply stage, as `flag.strategy` is (#274,
#323)."""

import json
from pathlib import Path

import pytest
from rang import core_config
from rang import core_pipeline as pipe

ROOT = Path(__file__).resolve().parents[1]
GOOD = (ROOT / "examples" / "ms-to-image" / "strategy.yaml").read_text(encoding="utf-8")
CODE = {"rang_core": "0.6.0", "git": "v0.6.0-1-gabc", "extension_sha256": "e" * 64}


def _config(tmp_path, text):
    path = tmp_path / "c.yaml"
    path.write_text("version: 1\n" + text, encoding="utf-8")
    return path


def test_config_check_refuses_a_missing_target_flag_strategy(tmp_path):
    path = _config(
        tmp_path,
        "run: {stages: [apply]}\napply: {target_flag: {strategy: gone.yaml}}\n",
    )
    with pytest.raises(pipe.Refused) as err:
        pipe.check_config(path)
    assert "apply.target_flag.strategy: no file" in str(err.value)
    assert str(tmp_path / "gone.yaml") in str(err.value)
    (tmp_path / "gone.yaml").write_text(GOOD, encoding="utf-8")
    pipe.check_config(path)


def test_config_check_refuses_a_target_flag_strategy_that_does_not_parse(tmp_path):
    (tmp_path / "s.yaml").write_text(
        "strategies:\n  - name: two\n    task: no_such_task\n", encoding="utf-8"
    )
    path = _config(
        tmp_path,
        "run: {stages: [apply]}\napply: {target_flag: {strategy: s.yaml}}\n",
    )
    with pytest.raises(pipe.Refused) as err:
        pipe.check_config(path)
    assert "apply.target_flag.strategy:" in str(err.value)
    assert "unknown task 'no_such_task'" in str(err.value)


def test_the_target_flag_strategy_is_an_apply_input_only(tmp_path):
    (tmp_path / "s.yaml").write_text(GOOD, encoding="utf-8")
    path = _config(tmp_path, "apply: {target_flag: {strategy: s.yaml}}\n")
    config, errors = core_config.resolve(core_config.load(path))
    assert errors == []
    inputs = pipe.stage_inputs(config, path, "apply")
    assert set(inputs) == {"apply.target_flag.strategy"}
    assert inputs["apply.target_flag.strategy"]["sha256"] == pipe._sha256_file(
        tmp_path / "s.yaml"
    )
    assert pipe.stage_inputs(config, path, "flag") == {}
    assert pipe._missing_model_files(config, path, ["flag", "image"]) == []
    # unset: nothing tracked, nothing checked
    path = _config(tmp_path, "")
    config, _ = core_config.resolve(core_config.load(path))
    assert pipe.stage_inputs(config, path, "apply") == {}


@pytest.fixture
def harness(tmp_path, monkeypatch):
    """execute with the MS inspection, preflight and stage work replaced:
    apply records that it ran."""
    ms = tmp_path / "x.ms"
    ms.mkdir()
    ran = []
    info = {"ms": ms, "telescope": "MeerKAT", "antennas": ["m000", "m001"]}
    monkeypatch.setattr(pipe, "inspect_ms", lambda ms: info)
    monkeypatch.setattr(pipe, "preflight", lambda *a: None)

    def apply(ctx):
        ran.append("apply")
        return {"stage": "apply"}

    monkeypatch.setattr(pipe, "STAGE_FUNCTIONS", {"apply": apply})
    monkeypatch.setattr(pipe, "code_identity", lambda: dict(CODE))
    (tmp_path / "s.yaml").write_text(GOOD, encoding="utf-8")
    path = _config(
        tmp_path,
        "run: {stages: [apply]}\napply: {target_flag: {strategy: s.yaml}}\n",
    )
    config = core_config.validate(core_config.load(path), ["apply"])

    def go(**kw):
        del ran[:]
        pipe.execute(
            config, path, ms, ["apply"], run_dir=tmp_path / "run", log=print, **kw
        )
        return list(ran)

    go.tmp, go.state = tmp_path, tmp_path / "run" / "state.json"
    return go


def test_an_edited_target_flag_strategy_refuses_until_forced(harness):
    assert harness() == ["apply"]
    assert harness() == []
    (harness.tmp / "s.yaml").write_text(GOOD + "\n# edited\n", encoding="utf-8")
    with pytest.raises(pipe.Refused) as err:
        harness()
    assert "apply finished with other contents of apply.target_flag.strategy" in str(
        err.value
    )
    assert harness(force=("apply",)) == ["apply"]
    assert harness() == []


def test_an_apply_from_before_553_adopts_the_strategy(harness):
    harness()
    state = json.loads(harness.state.read_text(encoding="utf-8"))
    state["stages"]["apply"]["inputs"] = {}  # what 3fde2626 recorded
    harness.state.write_text(json.dumps(state), encoding="utf-8")
    assert harness() == []
    state = json.loads(harness.state.read_text(encoding="utf-8"))
    assert set(state["stages"]["apply"]["inputs"]) == {"apply.target_flag.strategy"}
    assert "inputs_adopted" in state["stages"]["apply"]
    (harness.tmp / "s.yaml").write_text(GOOD + "\n# edited\n", encoding="utf-8")
    with pytest.raises(pipe.Refused, match="apply.target_flag.strategy"):
        harness()
