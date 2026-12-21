# SPDX-License-Identifier: MIT
"""What was written before the project's rename to snelkat (2026-12-21) is
still read, and what is written carries the new name (`snel.legacy`)."""

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from snel import core_compare, core_config, core_pipeline, legacy, replay
from snel.formats import flagversions, weightversions

ROOT = Path(__file__).resolve().parents[1]


def test_no_rang_package_is_installed():
    # An updated checkout may keep an ignored python/rang/__pycache__, which
    # Python offers as a namespace package without a file.
    code = (
        "import importlib.util as u; import snel; s = u.find_spec('rang'); "
        "print(s and s.origin)"
    )
    out = subprocess.run(
        [sys.executable, "-c", code],
        check=True,
        capture_output=True,
        text=True,
        cwd=ROOT / "docs",
    )
    assert out.stdout.strip() == "None"


def test_environment_takes_the_old_name_over_once():
    env = {
        "RANG_SOLVE_OPTIONS": "anderson=2",
        "RANG_TRACE": "old",
        "SNEL_TRACE": "new",
        "RANG_HEAVY_LOCK_DIR": "x",
        "RANG_CHECKALL_LOCKED": "1",
        "ORANGE_X": "1",
    }
    with pytest.warns(FutureWarning, match="RANG_SOLVE_OPTIONS: rang is now snelkat"):
        assert legacy.environment(env) == ["RANG_SOLVE_OPTIONS"]
    assert env["SNEL_SOLVE_OPTIONS"] == "anderson=2" and env["SNEL_TRACE"] == "new"
    assert not any(
        k.startswith("SNEL_HEAVY") or "CHECKALL_LOCKED" in k
        for k in env
        if k.startswith("SNEL_")
    )
    assert legacy.environment(env) == []


def test_modern_renames_schemas_and_keys_at_every_level():
    old = {
        "schema": "rang.receipt",
        "environment": {
            "rang_core": "0.6.0",
            "rang_environment": {"RANG_A": None, "RANG_HEAVY_X": "1"},
        },
        "stages": [{"code": {"rang_core": "0.6.0"}, "solver": "rang"}],
    }
    assert legacy.modern(old) == {
        "schema": "snel.receipt",
        "environment": {
            "snelkat": "0.6.0",
            "snel_environment": {"SNEL_A": None, "RANG_HEAVY_X": "1"},
        },
        "stages": [{"code": {"snelkat": "0.6.0"}, "solver": "rang"}],
    }
    assert legacy.modern({"rang_core": "old", "snelkat": "new"}) == {"snelkat": "new"}


def test_every_old_schema_maps_to_one_in_the_sources():
    text = "\n".join(
        p.read_text(encoding="utf-8")
        for p in (ROOT / "python/snel").rglob("*.py")
        if p.name != "legacy.py"
    )
    for new in legacy.SCHEMAS.values():
        assert f'"{new}"' in text or f'"{new.split("/")[0]}/' in text, new
    for new in legacy.KEYS.values():
        assert new in text, new


def test_run_dir_is_the_old_one_only_when_it_is_alone(tmp_path):
    ms = tmp_path / "d.ms"
    assert core_pipeline.default_run_dir(ms).name == "d.ms.snel-run"
    (tmp_path / "d.ms.rang-run").mkdir()
    assert core_pipeline.default_run_dir(ms).name == "d.ms.rang-run"
    (tmp_path / "d.ms.snel-run").mkdir()
    assert core_pipeline.default_run_dir(ms).name == "d.ms.snel-run"


def test_receipts_of_both_names_in_time_order(tmp_path):
    for name in ("run.2.rang", "run.3.snel", "run.1.rang"):
        (tmp_path / f"{name}-receipt.json").write_text("{}")
    names = [p.name for p in legacy.receipts(tmp_path, "run.*")]
    assert [n.split(".")[1] for n in names] == ["1", "2", "3"]


def test_old_archive_and_replay_receipt(tmp_path):
    path = tmp_path / "a.rang-receipt.json"
    path.write_text(
        json.dumps(
            {
                "schema": "rang.receipt",
                "command": ["rang-core", "run"],
                "environment": {"rang_core": "0.6.0"},
            }
        )
    )
    receipt = replay.load(path)
    receipt = receipt[0] if isinstance(receipt, tuple) else receipt
    assert receipt["environment"]["snelkat"] == "0.6.0"
    assert path.name.endswith(legacy.RECEIPT_SUFFIXES)
    assert legacy.schema("rang.archive") == core_compare.ARCHIVE_SCHEMA


def _table(path):
    path.mkdir(parents=True)
    (path / "table.dat").write_bytes(b"")


def test_original_flags_and_weights_of_before_are_the_originals(tmp_path):
    ms = tmp_path / "d.ms"
    top = flagversions.root(ms)
    _table(top / "flags.rang_original")
    _table(top / "weights.rang_original")
    listing = top / "FLAG_VERSION_LIST"
    listing.write_text("rang_original : saved by rang-core\n")
    assert flagversions.exists(ms, "snel_original")
    assert flagversions.saved_name(ms, "snel_original") == "rang_original"
    assert not flagversions.exists(ms, "other")
    assert weightversions.path(ms, "snel_original").name == "weights.rang_original"
    _table(top / "weights.snel_original")
    assert weightversions.path(ms, "snel_original").name == "weights.snel_original"


def test_subtraction_keywords_of_before_are_seen_and_replaced():
    from snel import line

    class Table:
        def __init__(self):
            self.keywords = {"RANG_UV_CONTSUB": {"order": 1}}

        def putcolkeyword(self, column, name, value):
            self.keywords[name] = value

        def removecolkeyword(self, column, name):
            del self.keywords[name]

        def flush(self):
            pass

    keywords = {"RANG_UV_CONTSUB": {"order": 1}}
    w = SimpleNamespace(
        table=Table(),
        layout={"descriptions": {"CORRECTED_DATA": {"keywords": keywords}}},
    )
    assert line._state(w, "CORRECTED_DATA", "SNEL_UV_CONTSUB") == {"order": 1}
    line._put_state(w, "CORRECTED_DATA", "SNEL_UV_CONTSUB", {"order": 2})
    assert w.table.keywords == {"SNEL_UV_CONTSUB": {"order": 2}}
    assert line._state(w, "CORRECTED_DATA", "SNEL_UV_CONTSUB") == {"order": 2}
    line._clear_state(w, "CORRECTED_DATA", "SNEL_UV_CONTSUB")
    assert w.table.keywords == {}
    assert line._state(w, "CORRECTED_DATA", "SNEL_UV_CONTSUB") is None


def test_an_interrupted_line_chunk_of_before_is_found(tmp_path):
    # Without its saved originals a resumed subtraction would subtract twice.
    from snel import line

    ms = tmp_path / "d.ms"
    top = flagversions.root(ms)
    top.mkdir()
    new = line._pending_path(ms, "CORRECTED_DATA")
    assert new.name == "snel-line-corrected_data-pending.npz"
    old = top / "rang-line-corrected_data-pending.npz"
    old.write_bytes(b"")
    assert line._pending_path(ms, "CORRECTED_DATA") == old


def test_configuration_with_the_old_schema_name():
    text = "schema: {}\nversion: 1\n"
    new, old = (
        core_config.resolve(core_config.loads(text.format(name)))
        for name in ("snel-config", "rang-config")
    )
    assert old == new


@pytest.mark.parametrize(
    "name", ["f3-calibrator-seed3.onnx", "f4-calibrator-seed2.onnx"]
)
def test_learned_weights_with_the_old_header(name):
    from snel import learned

    path = ROOT / "tests/data/learned" / name
    if b"rang.learned" not in path.read_bytes():
        pytest.skip("the Git LFS pointer")
    weights = learned.load(path)
    assert weights.header.stage in learned.STAGES
