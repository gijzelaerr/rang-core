"""Issue #213: `rang-core lightcurve` reads the run directory next to the MS
and refuses a MODEL_DATA that the last image did not write (selfcal's final
image writes none; the image stage only with image.write_model), unless
--allow-stale-model; lightcurve.json records the model's provenance."""

import json

import pytest
from rang import core_cli, core_ms_write
from rang import lightcurve as lc
from test_w2_commands import cli, make_ms, write_config

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


def _state(ms, stages, images=None):
    run = ms.with_name(ms.name + ".rang-run")
    run.mkdir()
    entries = {
        name: {"status": "done", "finished": f"2026-12-14T10:0{k}:00+00:00"}
        for k, name in enumerate(stages)
    }
    (run / "state.json").write_text(json.dumps({"stages": entries}), "utf-8")
    if images is not None:
        (run / "image").mkdir()
        (run / "image" / "summary.json").write_text(
            json.dumps({"images": images}), "utf-8"
        )


def _image(model):
    files = {"t-image.fits": "a", "t-model.fits": "b"}
    return {
        "field_id": 0,
        "argv": ["g", "-name", "/r/t"],
        "files": files,
        "model": model,
    }


def test_provenance_from_the_run_state(tmp_path):
    ms = tmp_path / "x.ms"
    assert lc.model_provenance(ms, 0, "MODEL_DATA")["status"] == "unknown"
    cases = [
        (["flag", "calibrate", "apply"], None, "unknown"),
        (["calibrate", "apply", "image"], [_image(None)], "stale"),
        (["calibrate", "apply", "image"], [_image({"rows": 1})], "current"),
        (["calibrate", "image", "apply"], [_image({"rows": 1})], "stale"),
        (["apply", "image", "selfcal"], [_image({"rows": 1})], "stale"),
    ]
    for k, (stages, images, status) in enumerate(cases):
        ms = tmp_path / f"{k}.ms"
        _state(ms, stages, images)
        got = lc.model_provenance(ms, 0, "MODEL_DATA")
        assert got["status"] == status, (stages, got)
        assert lc.model_provenance(ms, 0, "OTHER")["status"] == "unknown"
        assert lc.model_provenance(ms, 0, None)["status"] == "unknown"
    assert got["imaged_by"] == "selfcal" and "selfcal" in got["why"]
    _state(ms := tmp_path / "ok.ms", ["apply", "image"], [_image({"rows": 1})])
    got = lc.model_provenance(ms, 0, "MODEL_DATA")
    assert got["model_files"] == {"t-model.fits": "b"} and got["image_prefix"] == "/r/t"
    assert lc.model_provenance(ms, 1, "MODEL_DATA")["status"] == "stale"


def _lightcurve(ms, out, *extra):
    argv = ["lightcurve", str(ms), "--position", "0,0", "--no-images"]
    core_cli.dispatch([*argv, "--out", str(out), "--field", "TGT", *extra])
    return json.loads((out / "lightcurve.json").read_text("utf-8"))


def test_the_model_after_image_and_after_selfcal(tmp_path, capsys):
    ms = make_ms(tmp_path / "x.ms")
    written = "  write_model: true\n"
    config = write_config(
        tmp_path, written + "run: {stages: [flag, calibrate, apply, image]}\n"
    )
    cli("run", config, ms)
    got = _lightcurve(ms, tmp_path / "lc1")["model_provenance"]
    assert got["status"] == "current" and got["written_by"] == "image"
    assert got["model_files"]
    # selfcal's final image writes no model: refused, then allowed.
    config = write_config(
        tmp_path, written + "run: {stages: [selfcal]}\n", name="selfcal.yaml"
    )
    cli("run", config, ms)
    with pytest.raises(SystemExit) as exc:
        _lightcurve(ms, tmp_path / "lc2")
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert "selfcal stage's final image wrote no model" in err
    assert "--allow-stale-model" in err
    assert not (tmp_path / "lc2" / "lightcurve.json").exists()
    got = _lightcurve(ms, tmp_path / "lc3", "--allow-stale-model")
    assert got["model_provenance"]["status"] == "stale"
    assert got["model_provenance"]["allowed"] is True
    plain = _lightcurve(ms, tmp_path / "lc4", "--no-model")
    assert plain["model_provenance"]["status"] == "unknown"
    assert plain["settings"]["model_column"] is None
