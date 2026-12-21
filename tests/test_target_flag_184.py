# SPDX-License-Identifier: MIT
"""Issue #184: `apply.target_flag`, a Tricolour pass on the corrected data
of the target fields after apply's tables, off by default."""

import importlib.util
import json
import shutil
from pathlib import Path

import numpy as np
import pytest
from snel import core_config, core_ms, core_ms_write

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "w2_for_tf", ROOT / "tests/test_w2_commands.py"
)
w2 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(w2)

needs_writer = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


def test_default_leaves_the_apply_hash_unchanged():
    config, errors = core_config.resolve(core_config.loads("version: 1\n"))
    assert not errors
    assert config["apply"]["target_flag"]["strategy"] is None
    without = {
        **config,
        "apply": {k: v for k, v in config["apply"].items() if k != "target_flag"},
    }
    assert core_config.stage_hash(config, "apply") == core_config.stage_hash(
        without, "apply"
    )
    tf = {**config["apply"]["target_flag"], "strategy": "tricolour:default"}
    on = {**config, "apply": {**config["apply"], "target_flag": tf}}
    assert core_config.stage_hash(on, "apply") != core_config.stage_hash(
        config, "apply"
    )
    assert core_config.stage_hash(on, "flag") == core_config.stage_hash(config, "flag")


def _summary(ms):
    path = ms.with_name(ms.name + ".snel-run") / "apply" / "summary.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _flags(ms):
    with core_ms.open_table(ms) as t:
        return t.getcol("FLAG"), t.getcol("FIELD_ID")


STAGES = "run: {stages: [flag, calibrate, apply]}\n"


@needs_writer
def test_the_pass_flags_the_corrected_fields_only(tmp_path):
    plain, flagged = tmp_path / "plain", tmp_path / "flagged"
    plain.mkdir()
    ms = w2.make_ms(plain / "x.ms")
    shutil.copytree(plain, flagged)
    w2.cli("run", w2.write_config(plain, STAGES), ms)
    assert "target_flag" not in _summary(ms)
    other = flagged / "x.ms"
    extra = STAGES + "apply: {target_flag: {strategy: strategy.yaml, fields: [fcal]}}\n"
    w2.cli("run", w2.write_config(flagged, extra), other)
    record = _summary(other)["target_flag"]
    assert record["column"] == "CORRECTED_DATA" and record["subtract"] is None
    assert record["field_ids"] == [0] and record["steps"] >= 1
    f0, fid = _flags(ms)
    f1, _ = _flags(other)
    assert np.array_equal(f1[fid == 1], f0[fid == 1])  # not the target
    assert np.all(f1[fid == 0] >= f0[fid == 0])  # OR'd
    assert record["added"] == int(f1.sum() - f0.sum()) > 0
    assert record["flagged_after"] > record["flagged_before"]


@needs_writer
def test_subtract_model_needs_model_data_and_subtracts_it(tmp_path, capsys):
    one, two = tmp_path / "one", tmp_path / "two"
    one.mkdir()
    ms = w2.make_ms(one / "x.ms")
    shutil.copytree(one, two)
    plain = tmp_path / "plain"
    shutil.copytree(one, plain)
    extra = STAGES + (
        "apply: {target_flag: {strategy: strategy.yaml, fields: [fcal], "
        "subtract_model: true}}\n"
    )
    with pytest.raises(SystemExit):
        w2.cli("run", w2.write_config(one, extra), ms)
    assert "subtract_model: the MS has no MODEL_DATA" in capsys.readouterr().err
    # A zero MODEL_DATA flags as no subtraction does.
    from snel import core_writeback as wb

    other = two / "x.ms"
    with wb.WriteBack(other, stage="test") as w:
        w.ensure_column("MODEL_DATA")
    w2.cli("run", w2.write_config(two, extra), other)
    assert _summary(other)["target_flag"]["subtract"] == "MODEL_DATA"
    no_sub = (
        STAGES + "apply: {target_flag: {strategy: strategy.yaml, fields: [fcal]}}\n"
    )
    w2.cli("run", w2.write_config(plain, no_sub), plain / "x.ms")
    assert np.array_equal(_flags(other)[0], _flags(plain / "x.ms")[0])
