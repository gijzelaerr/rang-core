# SPDX-License-Identifier: MIT
"""The S-band gate's copy step (research/sband-gate.md, script fix of 2026-12-04):
`sg.py copy-ms` copies every file of the MS, `table.lock` included, and its check
fails when a file of the source is missing from the copy. A stand-in directory
tree; the FLAG hashes are stubbed."""

import json
import os
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "research/results/sband-gate/scripts"
HASH = {"rows": 3, "flag_sha256": "a", "flag_row_sha256": "b"}


@pytest.fixture
def sg(monkeypatch):
    env, path, mods = dict(os.environ), list(sys.path), set(sys.modules)
    os.environ["SG_BLOCK"] = "S0"
    sys.path.insert(0, str(SCRIPTS))
    stale = {n: sys.modules.pop(n) for n in ("e2_post", "ug", "sg") if n in sys.modules}
    try:
        import sg

        monkeypatch.setattr(sg.P, "flag_hash", lambda ms: dict(HASH))
        monkeypatch.setattr(
            sg.ug, "write", lambda path, rec: Path(path).write_text(json.dumps(rec))
        )
        yield sg
    finally:
        for name in set(sys.modules) - mods:
            if str(getattr(sys.modules[name], "__file__", "") or "").startswith(
                str(SCRIPTS.parents[1])
            ):
                del sys.modules[name]
        sys.modules.update(stale)
        sys.path[:] = path
        os.environ.clear()
        os.environ.update(env)


def make_ms(root):
    ms = root / "src" / "x.ms"
    for sub in ("", "DATA_DESCRIPTION", "FIELD"):
        d = ms / sub
        d.mkdir(parents=True, exist_ok=True)
        (d / "table.dat").write_bytes(b"dat " + sub.encode())
        (d / "table.lock").write_bytes(b"lock state " + sub.encode())
    (root / "input.json").write_text(json.dumps(HASH))
    return ms


def test_copy_keeps_table_lock(sg, tmp_path):
    src = make_ms(tmp_path)
    copy, r = tmp_path / "run" / "x.ms", tmp_path / "R"
    r.mkdir()
    assert sg.copy_ms(copy, r, src, tmp_path / "input.json") == 0
    rec = json.loads((r / "copy-ms.json").read_text())
    assert rec["files"] == 6 and rec["differ"] == []
    for sub in ("", "DATA_DESCRIPTION", "FIELD"):
        assert (copy / sub / "table.lock").read_bytes() == (
            src / sub / "table.lock"
        ).read_bytes()


def test_check_sees_a_missing_lock(sg, tmp_path, monkeypatch):
    src = make_ms(tmp_path)
    copy, r = tmp_path / "run" / "x.ms", tmp_path / "R"
    r.mkdir()
    import shutil
    import types

    def drop_locks(a, b):  # the old behaviour
        return shutil.copytree(a, b, ignore=shutil.ignore_patterns("table.lock"))

    monkeypatch.setattr(
        sg, "shutil", types.SimpleNamespace(copytree=drop_locks, rmtree=shutil.rmtree)
    )
    assert sg.copy_ms(copy, r, src, tmp_path / "input.json") == 3
    rec = json.loads((r / "copy-ms.json").read_text())
    assert sorted(rec["differ"]) == [
        "DATA_DESCRIPTION/table.lock",
        "FIELD/table.lock",
        "table.lock",
    ]
