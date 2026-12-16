# SPDX-License-Identifier: MIT
"""Issue #556: a stage that fails marks the later finished stages stale, as
a success does, and drops their flag versions when the failed attempt put
earlier flags back or wrote FLAG."""

import json
from pathlib import Path

import pytest
from rang import core_config, core_writeback
from rang import core_pipeline as pipe

ROOT = Path(__file__).resolve().parents[1]
GOOD = (ROOT / "examples" / "ms-to-image" / "strategy.yaml").read_text(encoding="utf-8")
CODE = {"rang_core": "0.6.0", "git": "v0.6.0-1-gabc", "extension_sha256": "e" * 64}


@pytest.fixture
def harness(tmp_path, monkeypatch):
    """execute with the MS inspection, preflight and stage work replaced.
    `go.fail[stage]` makes that stage raise after doing `go.before_fail`."""
    ms = tmp_path / "x.ms"
    ms.mkdir()
    ran = []
    info = {"ms": ms, "telescope": "MeerKAT", "antennas": ["m000", "m001"]}
    monkeypatch.setattr(pipe, "inspect_ms", lambda ms: info)
    monkeypatch.setattr(pipe, "preflight", lambda *a: None)
    monkeypatch.setattr(pipe, "ms_fingerprint", lambda ms: {})
    monkeypatch.setattr(pipe, "code_identity", lambda: dict(CODE))

    def stage(name):
        def run(ctx):
            ran.append(name)
            if name in go.fail:
                go.before_fail(ctx)
                raise pipe.StageFailed("broken")
            if name in ("flag", "selfcal"):
                ctx["entry"]["flag_version"] = f"rang_{name}_v{len(ran)}"
            return {"stage": name}

        return run

    monkeypatch.setattr(
        pipe,
        "STAGE_FUNCTIONS",
        {s: stage(s) for s in ("flag", "image", "selfcal")},
    )
    (tmp_path / "s.yaml").write_text(GOOD, encoding="utf-8")
    path = tmp_path / "c.yaml"
    path.write_text(
        "version: 1\nrun: {stages: [flag, image, selfcal]}\n"
        "flag: {strategy: s.yaml}\nimage: {size: [64, 64], scale: 1asec}\n",
        encoding="utf-8",
    )
    config = core_config.validate(core_config.load(path), ["flag", "image", "selfcal"])

    def go(stages=("flag", "image", "selfcal"), **kw):
        del ran[:]
        pipe.execute(
            config, path, ms, list(stages), run_dir=tmp_path / "run", log=print, **kw
        )
        return list(ran)

    go.fail = set()
    go.before_fail = lambda ctx: None
    go.state = tmp_path / "run" / "state.json"
    return go


def _stages(harness):
    return json.loads(harness.state.read_text(encoding="utf-8"))["stages"]


def test_a_failed_stage_marks_later_stages_stale(harness):
    assert harness() == ["flag", "image", "selfcal"]
    version = _stages(harness)["selfcal"]["flag_version"]
    harness.fail = {"flag"}
    with pytest.raises(pipe.StageFailed, match="flag: broken"):
        harness(force=("flag",))
    stages = _stages(harness)
    assert stages["flag"]["status"] == "failed"
    for name in ("image", "selfcal"):
        assert stages[name]["status"] == "stale"
        assert stages[name]["stale_since"].startswith("flag failed ")
    # nothing was put back or written: the later flag version is kept
    assert stages["selfcal"]["flag_version"] == version
    # a standalone downstream command no longer skips
    harness.fail = set()
    assert harness(stages=("image",)) == ["image"]


def test_a_failed_stage_that_changed_flags_drops_later_flag_versions(harness):
    harness()
    harness.fail = {"flag"}

    def wrote(ctx):  # restore_before's record, then a FLAG write
        ctx["entry"]["saved_before_restore"] = "rang_rerun_x"

    harness.before_fail = wrote
    with pytest.raises(pipe.StageFailed):
        harness(force=("flag",))
    stages = _stages(harness)
    assert stages["selfcal"]["status"] == "stale"
    assert "flag_version" not in stages["selfcal"]


def test_a_failed_stage_that_wrote_flag_drops_later_flag_versions(harness):
    harness()
    harness.fail = {"flag"}
    harness.before_fail = lambda ctx: core_writeback.add_flag_writes(1)
    with pytest.raises(pipe.StageFailed):
        harness(force=("flag",))
    assert "flag_version" not in _stages(harness)["selfcal"]


def test_a_run_after_the_failure_recovers(harness):
    harness()
    harness.fail = {"image"}
    with pytest.raises(pipe.StageFailed):
        harness(force=("image",))
    stages = _stages(harness)
    assert stages["flag"]["status"] == "done"
    assert stages["selfcal"]["status"] == "stale"
    harness.fail = set()
    assert harness() == ["image", "selfcal"]
    assert {s["status"] for s in _stages(harness).values()} == {"done"}
