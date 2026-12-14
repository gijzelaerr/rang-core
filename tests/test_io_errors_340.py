# SPDX-License-Identifier: MIT
"""Issue #340 (audit row 12): a stage command on a Measurement Set with a
missing subtable or an unreadable column ends with a message and an exit
status, not a Python traceback: a read failure before anything runs is a
refusal (exit 2), one during a stage a failure naming the path (exit 1)."""

import json
import shutil

import pytest
from rang import core_ms
from test_w2_commands import cli, make_ms, write_config


def _state(ms):
    path = ms.with_name(ms.name + ".rang-run") / "state.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def test_a_missing_subtable_is_refused_before_anything_is_written(tmp_path, capsys):
    ms = make_ms(tmp_path / "x.ms")
    config = write_config(tmp_path)
    shutil.rmtree(ms / "ANTENNA")
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        cli("--no-receipt", "flag", config, ms)
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert "refused" in err and "cannot be read as a Measurement Set" in err
    assert "ANTENNA" in err and "Traceback" not in err
    assert not (ms.parent / "x.ms.flagversions").exists()
    assert _state(ms) is None or not _state(ms)["stages"]


def test_an_unreadable_column_fails_the_stage_naming_the_data(tmp_path, capsys):
    ms = make_ms(tmp_path / "x.ms")
    config = write_config(tmp_path)
    # FLAG's TiledShapeStMan data file: the table opens, FLAG cannot be read.
    files = sorted(p.name for p in ms.glob("table.f*_TSM*"))
    assert files
    for name in files:
        probe = tmp_path / f"probe-{name}.ms"
        shutil.copytree(ms, probe)
        (probe / name).unlink()
        with core_ms.open_table(probe) as t:
            try:
                t.getcol("FLAG", 0, 1)
            except OSError:
                break
    else:
        pytest.fail("no data file of FLAG found")
    (ms / name).unlink()
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        cli("--no-receipt", "flag", config, ms)
    assert exc.value.code == 1
    err = capsys.readouterr().err
    assert "failed: flag: reading or writing" in err and str(ms) in err
    assert "Traceback" not in err
    assert _state(ms)["stages"]["flag"]["status"] == "failed"
