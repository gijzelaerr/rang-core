"""Issue #280: a resumed run keeps one current receipt per stage. Pipeline
receipts gain `attempts` (the stages they ran) and `supersedes`; the run's
`receipts/index.json` names the receipt that counts for each stage, and
`watch` and the MCP `run_status` read it."""

import json
import os

import pytest
from rang import mcp_tools, watch
from test_w2_commands import cli, fake_gemclean, make_ms, pytestmark, write_config  # noqa: F401

STAGES = "run: {stages: [flag, calibrate, image]}\n"


def _failing(tmp_path):
    if os.name == "nt":
        path = tmp_path / "failing-gemclean.cmd"
        path.write_text("@exit /b 3\r\n", encoding="utf-8")
    else:
        path = tmp_path / "failing-gemclean"
        path.write_text("#!/bin/sh\nexit 3\n", encoding="utf-8")
        path.chmod(0o755)
    return path


def _receipt(run, name):
    return json.loads((run / "receipts" / name).read_text(encoding="utf-8"))


def test_a_resumed_run_has_one_current_receipt_per_stage(tmp_path):
    ms = make_ms(tmp_path / "x.ms")
    run = ms.with_name("x.ms.rang-run")
    bad = write_config(tmp_path, STAGES, name="bad.yaml", gemclean=_failing(tmp_path))
    with pytest.raises(SystemExit):
        cli("run", bad, ms)
    good = write_config(
        tmp_path, STAGES, name="good.yaml", gemclean=fake_gemclean(tmp_path)
    )
    cli("run", good, ms)
    index = json.loads((run / "receipts" / "index.json").read_text(encoding="utf-8"))
    first, second = (r["receipt"] for r in index["receipts"])
    assert first != second
    assert [r["exit"] for r in index["receipts"]] == [1, 0]
    assert index["receipts"][0]["attempts"] == {"flag": 1, "calibrate": 1, "image": 1}
    assert index["receipts"][1]["attempts"] == {"image": 2}
    assert index["stages"] == {
        "flag": {"receipt": first, "attempt": 1, "status": "done"},
        "calibrate": {"receipt": first, "attempt": 1, "status": "done"},
        "image": {"receipt": second, "attempt": 2, "status": "done"},
    }
    assert _receipt(run, second)["supersedes"] == {"image": first}
    assert _receipt(run, first)["supersedes"] == {}
    # the readers
    want = {"flag": first, "calibrate": first, "image": second}
    assert watch.snapshot(run)["current_receipts"] == want
    assert mcp_tools.Tools().run_status(str(run))["current_receipts"] == want
    assert "  receipts: 2 (current per stage: 2)" in watch.render(watch.snapshot(run))
