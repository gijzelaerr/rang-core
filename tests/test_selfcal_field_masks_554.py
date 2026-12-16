# SPDX-License-Identifier: MIT
"""Issue #554: selfcal FITS masks given by a `{field}` template are stage
inputs (#274), one per field selfcal images, and a missing one is refused
before anything runs once the MS's field names are known."""

import json

import pytest
from rang import core_config
from rang import core_pipeline as pipe

CODE = {"rang_core": "0.6.0", "git": "v0.6.0-1-gabc", "extension_sha256": "e" * 64}
INFO = {"telescope": "MeerKAT", "antennas": ["m000", "m001"], "fields": ["CAL", "T1"]}
SELFCAL = (
    "run: {stages: [selfcal]}\n"
    "image: {fields: [all], size: [64, 64], scale: 1asec}\n"
    "selfcal: {rounds: 2, cleanmask_method: ['m-{field}.fits', none]}\n"
)


def _config(tmp_path, text):
    path = tmp_path / "c.yaml"
    path.write_text("version: 1\n" + text, encoding="utf-8")
    return path


def _masks(tmp_path, *names):
    for name in names:
        (tmp_path / f"m-{name}.fits").write_bytes(name.encode())


def test_field_masks_are_selfcal_inputs_per_field(tmp_path):
    _masks(tmp_path, "CAL", "T1")
    path = _config(tmp_path, SELFCAL)
    config = core_config.validate(core_config.load(path), ["selfcal"])
    inputs = pipe.stage_inputs(config, path, "selfcal", INFO)
    assert set(inputs) == {
        "selfcal.cleanmask_method[0][CAL]",
        "selfcal.cleanmask_method[0][T1]",
    }
    assert inputs["selfcal.cleanmask_method[0][T1]"]["path"] == str(
        tmp_path / "m-T1.fits"
    )
    assert inputs["selfcal.cleanmask_method[0][T1]"]["sha256"] == pipe._sha256_file(
        tmp_path / "m-T1.fits"
    )
    # without the MS's fields, as before: nothing to expand
    assert pipe.stage_inputs(config, path, "selfcal") == {}
    assert pipe.stage_inputs(config, path, "image", INFO) == {}


def test_only_the_fields_selfcal_images(tmp_path):
    _masks(tmp_path, "T1")
    path = _config(tmp_path, SELFCAL.replace("fields: [all]", "fields: [T1]"))
    config = core_config.validate(core_config.load(path), ["selfcal"])
    assert set(pipe.stage_inputs(config, path, "selfcal", INFO)) == {
        "selfcal.cleanmask_method[0][T1]"
    }
    assert pipe._missing_model_files(config, path, ["selfcal"], INFO) == []


def test_a_missing_field_mask_is_named(tmp_path):
    _masks(tmp_path, "CAL")
    path = _config(tmp_path, SELFCAL)
    config = core_config.validate(core_config.load(path), ["selfcal"])
    missing = pipe._missing_model_files(config, path, ["selfcal"], INFO)
    assert missing == [
        f"selfcal.cleanmask_method[0][T1]: no file {tmp_path / 'm-T1.fits'}"
    ]
    assert pipe._missing_model_files(config, path, ["selfcal"]) == []


@pytest.fixture
def harness(tmp_path, monkeypatch):
    ms = tmp_path / "x.ms"
    ms.mkdir()
    ran = []
    monkeypatch.setattr(pipe, "inspect_ms", lambda ms: dict(INFO, ms=ms))
    monkeypatch.setattr(pipe, "preflight", lambda *a: None)

    def selfcal(ctx):
        ran.append("selfcal")
        return {"stage": "selfcal"}

    monkeypatch.setattr(pipe, "STAGE_FUNCTIONS", {"selfcal": selfcal})
    monkeypatch.setattr(pipe, "code_identity", lambda: dict(CODE))
    _masks(tmp_path, "CAL", "T1")
    path = _config(tmp_path, SELFCAL)
    config = core_config.validate(core_config.load(path), ["selfcal"])

    def go(**kw):
        del ran[:]
        pipe.execute(
            config, path, ms, ["selfcal"], run_dir=tmp_path / "run", log=print, **kw
        )
        return list(ran)

    go.tmp, go.state = tmp_path, tmp_path / "run" / "state.json"
    return go


def test_an_edited_field_mask_refuses_until_forced(harness):
    assert harness() == ["selfcal"]
    assert harness() == []
    (harness.tmp / "m-T1.fits").write_bytes(b"edited")
    with pytest.raises(pipe.Refused) as err:
        harness()
    assert "other contents of selfcal.cleanmask_method[0][T1]" in str(err.value)
    assert harness(force=("selfcal",)) == ["selfcal"]
    assert harness() == []


def test_a_missing_field_mask_refuses_before_selfcal_runs(harness):
    (harness.tmp / "m-CAL.fits").unlink()
    with pytest.raises(pipe.Refused, match=r"cleanmask_method\[0\]\[CAL\]: no file"):
        harness()
    assert not harness.state.exists() or "selfcal" not in json.loads(
        harness.state.read_text(encoding="utf-8")
    ).get("stages", {})


def test_config_check_with_an_ms_refuses_a_missing_field_mask(tmp_path, monkeypatch):
    _masks(tmp_path, "CAL")
    path = _config(tmp_path, SELFCAL)
    ms = tmp_path / "x.ms"
    ms.mkdir()
    monkeypatch.setattr(pipe, "inspect_ms", lambda ms: dict(INFO, ms=ms))
    for name in ("preflight",):
        monkeypatch.setattr(pipe, name, lambda *a: None)
    for name in (
        "scope_warnings",
        "image_warnings",
        "strategy_width_warnings",
        "reweight_warnings",
        "per_scan_warnings",
    ):
        monkeypatch.setattr(pipe, name, lambda *a: [])
    with pytest.raises(pipe.Refused) as err:
        pipe.check_config(path, ms=ms)
    assert "selfcal.cleanmask_method[0][T1]: no file" in str(err.value)
    pipe.check_config(path)  # without the MS: the field names are not known
    _masks(tmp_path, "T1")
    pipe.check_config(path, ms=ms)
