"""Issue #475: apply.reweight on scans too short for minsamp gives a field
weight 0 everywhere. config check and run warn per field before the stage,
apply warns per field after it, and imaging such a field is refused."""

import json

import numpy as np
import pytest
from rang import core_pipeline, reweight
from test_w2_commands import cli, fake_gemclean, make_ms, pytestmark, write_config  # noqa: F401

STAGES = "run: {stages: [flag, calibrate, apply, image]}\n"


def _config(tmp_path, minsamp):
    path = write_config(
        tmp_path,
        STAGES + f"apply: {{reweight: {{mode: stokes_v, minsamp: {minsamp}}}}}\n",
        name=f"c{minsamp}.yaml",
        gemclean=fake_gemclean(tmp_path),
    )
    text = path.read_text(encoding="utf-8").replace(
        "image:\n", "image:\n  fields: [CAL]\n"
    )
    path.write_text(text, encoding="utf-8")
    return path


def test_unreachable_counts_rows_times_chanbin(tmp_path):
    info = core_pipeline.inspect_ms(make_ms(tmp_path / "x.ms"))
    # 20 integrations per scan, chanbin 16 of 16 channels: 320 samples a block
    settings = reweight.Settings(mode="stokes_v", minsamp=400)
    assert reweight.unreachable(info["rows"], [0, 1], settings, 16) == {0: 320, 1: 320}
    assert (
        reweight.unreachable(info["rows"], [0, 1], reweight.Settings(minsamp=320), 16)
        == {}
    )
    settings = reweight.Settings(minsamp=200, timebin="10s", fill=False)
    assert set(reweight.unreachable(info["rows"], [0], settings, 16)) <= {0}


def test_a_short_field_is_warned_about_and_not_imaged(tmp_path, capsys):
    ms = make_ms(tmp_path / "x.ms")
    config = _config(tmp_path, 400)
    cli("config", "check", config, ms)
    err = capsys.readouterr().err
    assert "field 'CAL' reaches at most 320 samples per block, below minsamp 400" in err
    with pytest.raises(SystemExit) as exc:
        cli("--no-receipt", "run", config, ms)
    assert exc.value.code == 1
    err = capsys.readouterr().err
    assert "field 'CAL' has weight 0 on every unflagged cell" in err
    run = ms.with_name("x.ms.rang-run")
    summary = json.loads((run / "apply" / "summary.json").read_text(encoding="utf-8"))
    assert summary["reweight"]["fields_all_weight_0"] == [0]
    assert any("every unflagged cell of field 'CAL'" in w for w in summary["warnings"])


def test_a_field_that_reaches_minsamp_is_unchanged(tmp_path, capsys):
    ms = make_ms(tmp_path / "x.ms")
    state = cli("--no-receipt", "run", _config(tmp_path, 200), ms)
    assert state["stages"]["image"]["status"] == "done"
    assert "minsamp" not in capsys.readouterr().err
    run = ms.with_name("x.ms.rang-run")
    summary = json.loads((run / "apply" / "summary.json").read_text(encoding="utf-8"))
    assert summary["reweight"]["fields_all_weight_0"] == []
    assert np.isfinite(summary["reweight"]["blocks_with_weight"])
