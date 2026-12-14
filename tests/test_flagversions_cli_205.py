# SPDX-License-Identifier: MIT
"""Issue #205: `rang-core flagversions MS|STORE list | save | restore |
delete`, CASA's flagmanager as a command, on an MS and on an MSv4 store."""

import json

import numpy as np
import pytest
from rang import core_cli, core_ms, core_ms_write, msv4, msv4_convert
from rang.formats import flagversions
from test_w2_commands import make_ms


def _cli(*argv):
    return core_cli.main(["--no-receipt", "flagversions", *[str(a) for a in argv]])


def _flags(ms):
    with core_ms.open_table(ms) as t:
        return t.getcol("FLAG"), t.getcol("FLAG_ROW")


def _refused(capsys, *argv, code=2):
    with pytest.raises(SystemExit) as exc:
        _cli(*argv)
    assert exc.value.code == code
    return capsys.readouterr().err


def test_list_save_restore_delete_on_an_ms(tmp_path, capsys):
    ms = make_ms(tmp_path / "x.ms")
    _cli(ms, "list")
    assert "no flag versions" in capsys.readouterr().out
    before = _flags(ms)
    _cli(ms, "save", "before", "--comment", "as made")
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("FLAG", np.ones_like(before[0]))
    flagged = _flags(ms)
    capsys.readouterr()
    _cli(ms, "list", "--json")
    assert json.loads(capsys.readouterr().out) == [
        {"name": "before", "comment": "as made"}
    ]
    _cli(ms, "restore", "before")
    out = capsys.readouterr().out
    assert "restored before" in out
    after = _flags(ms)
    assert after[0].tobytes() == before[0].tobytes()
    assert after[1].tobytes() == before[1].tobytes()
    # The flags the restore replaced were saved first.
    names = [n for n, _ in flagversions.versions(ms)]
    backup = names[-1]
    assert backup.startswith("rang_restore_") and backup in out
    f, r = flagversions.load(ms, backup)
    assert f.tobytes() == flagged[0].tobytes() and r.tobytes() == flagged[1].tobytes()
    _cli(ms, "delete", backup)
    assert [n for n, _ in flagversions.versions(ms)] == ["before"]
    assert not (flagversions.root(ms) / f"flags.{backup}").exists()
    # A deleted name can be saved again.
    _cli(ms, "save", backup)
    assert backup in [n for n, _ in flagversions.versions(ms)]


def test_refusals_name_the_problem(tmp_path, capsys):
    ms = make_ms(tmp_path / "x.ms")
    _cli(ms, "save", "v1")
    capsys.readouterr()
    assert "exists" in _refused(capsys, ms, "save", "v1")
    assert "not allowed" in _refused(capsys, ms, "save", "a:b")
    assert "does not exist" in _refused(capsys, ms, "restore", "nope")
    assert "does not exist" in _refused(capsys, ms, "delete", "nope")
    assert "does not exist" in _refused(capsys, tmp_path / "no.ms", "list")
    with pytest.raises(SystemExit) as exc:
        _cli(ms, "restore")
    assert exc.value.code == 2


def test_restore_without_backup_saves_nothing(tmp_path, capsys):
    ms = make_ms(tmp_path / "x.ms")
    _cli(ms, "save", "v1")
    _cli(ms, "restore", "v1", "--no-backup")
    assert [n for n, _ in flagversions.versions(ms)] == ["v1"]


@pytest.mark.skipif(not msv4.has_msv4(), reason="the [msv4] extra is absent")
def test_a_store_has_the_same_commands(tmp_path, capsys):
    ms = make_ms(tmp_path / "x.ms")
    store = tmp_path / "x.ps.zarr"
    msv4_convert.ms_to_store(ms, store)
    files = {p: p.read_bytes() for p in store.rglob("*") if p.is_file()}
    _cli(store, "save", "v1")
    _cli(store, "restore", "v1")
    _cli(store, "delete", "v1")
    capsys.readouterr()
    _cli(store, "list", "--json")
    names = [r["name"] for r in json.loads(capsys.readouterr().out)]
    assert len(names) == 1 and names[0].startswith("rang_restore_")
    # Restoring the flags just saved leaves every byte of the store as it was.
    after = {p: p.read_bytes() for p in store.rglob("*") if p.is_file()}
    changed = [p for p in files if after.get(p) != files[p]]
    assert not changed, changed
