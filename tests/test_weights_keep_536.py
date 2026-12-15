# SPDX-License-Identifier: MIT
"""Issue #536 (research/weights-keep-536.md): the archive weights survive.
Before the first weight write of a write-back session, WEIGHT, SIGMA and the
spectra as found are saved once as weight version rang_original; later
sessions keep it; a flag-only session saves none; a failing save writes no
weight; restore (and `rang-core weightversions`) gives back the bytes."""

import importlib.util
import json
import shutil
from pathlib import Path

import numpy as np
import pytest
from rang import core_cli, core_ms, core_ms_write, initweights
from rang import core_writeback as wb
from rang.formats import weightversions

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "w1_for_536", ROOT / "examples/w1_writeback.py"
)
w1 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(w1)
_spec2 = importlib.util.spec_from_file_location(
    "w2_for_536", ROOT / "tests/test_w2_commands.py"
)
w2 = importlib.util.module_from_spec(_spec2)
_spec2.loader.exec_module(w2)

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
NCHAN = 8


def _cols(ms, names=weightversions.COLUMNS):
    with core_ms.open_table(ms) as t:
        have = t.colnames()
        return {c: t.getcol(c) for c in names if c in have}


@pytest.fixture
def ms(tmp_path):
    """An MS with WEIGHT, SIGMA and a WEIGHT_SPECTRUM of archive values that
    differ per channel (as katdal's do)."""
    path = w1.make_ms(tmp_path / "x.ms", 120, NCHAN)
    rng = np.random.default_rng(536)
    with wb.WriteBack(path, stage="setup") as w:
        w.ensure_column(
            "WEIGHT_SPECTRUM",
            init=lambda s, n: rng.uniform(0.5, 2.0, (n, NCHAN, 4)),
        )
        for start, n in w.chunks():
            w.write("WEIGHT", start, rng.uniform(1, 3, (n, 4)).astype(np.float32))
            w.write("SIGMA", start, rng.uniform(1, 3, (n, 4)).astype(np.float32))
    # The setup wrote weights, so it saved a version: remove it, so the
    # fixture's values are the archive's.
    shutil.rmtree(weightversions.path(path, wb.DEFAULT_BACKUP))
    return path


def test_flag_only_session_saves_no_weights(ms):
    with wb.WriteBack(ms) as w:
        for start, n in w.chunks():
            w.write_flags(start, np.ones((n, NCHAN, 4), bool))
    assert weightversions.versions(ms) == []


def test_first_weight_write_saves_once_and_restore_gives_bytes_back(ms):
    archive = _cols(ms)
    assert set(archive) == {"WEIGHT", "SIGMA", "WEIGHT_SPECTRUM"}
    with wb.WriteBack(ms, stage="reweight") as w:
        for start, n in w.chunks(50):
            w.write("WEIGHT_SPECTRUM", start, np.full((n, NCHAN, 4), 7, np.float32))
            w.write("WEIGHT", start, np.full((n, 4), 7, np.float32))
    assert weightversions.versions(ms) == ["rang_original"]
    assert wb.read_journal(ms)["weight_backup"] == "rang_original"
    for c, v in archive.items():
        assert np.array_equal(weightversions.load(ms, "rang_original", c), v), c
    assert np.all(_cols(ms)["WEIGHT_SPECTRUM"] == 7)  # written as before
    # A second session changes the weights again; the version keeps the archive's.
    with wb.WriteBack(ms, stage="again") as w:
        w.write("WEIGHT", 0, np.full((10, 4), 9, np.float32))
    for c, v in archive.items():
        assert np.array_equal(weightversions.load(ms, "rang_original", c), v), c
    done = wb.restore_weights(ms, chunk_rows=33)
    assert done == {"rows": 120, "columns": list(archive), "spread": []}
    for c, v in _cols(ms).items():
        assert v.dtype == archive[c].dtype
        assert v.tobytes() == archive[c].tobytes(), c


def test_failed_save_writes_no_weight(ms, monkeypatch):
    archive = _cols(ms)

    def broken(*args, **kwargs):
        raise OSError("No space left on device")

    monkeypatch.setattr(weightversions, "save", broken)
    with pytest.raises(OSError, match="No space"), wb.WriteBack(ms) as w:
        w.write("WEIGHT", 0, np.zeros((5, 4), np.float32))
    for c, v in _cols(ms).items():
        assert np.array_equal(v, archive[c]), c


def test_added_spectrum_is_not_saved_and_restore_spreads_weight(tmp_path):
    ms = w1.make_ms(tmp_path / "y.ms", 60, NCHAN)
    archive = _cols(ms)
    assert "WEIGHT_SPECTRUM" not in archive
    with wb.WriteBack(ms) as w:
        initweights.ones(w)  # data.write_weights: adds WEIGHT_SPECTRUM, writes all
    assert weightversions.columns(ms, "rang_original") == ["WEIGHT", "SIGMA"]
    assert np.all(_cols(ms)["SIGMA"] == 1)
    done = wb.restore_weights(ms)
    assert done["spread"] == ["WEIGHT_SPECTRUM"]
    now = _cols(ms)
    for c in ("WEIGHT", "SIGMA"):
        assert np.array_equal(now[c], archive[c]), c
    assert np.array_equal(
        now["WEIGHT_SPECTRUM"], np.repeat(archive["WEIGHT"][:, None], NCHAN, 1)
    )


def test_reweight_run_keeps_archive_and_cli_restores(tmp_path, capsys):
    ms = w2.make_ms(tmp_path / "x.ms", ncorr=4)
    archive = _cols(ms)
    config = w2.write_config(
        tmp_path,
        "run: {stages: [flag, calibrate, apply]}\n"
        "apply: {reweight: {mode: stokes_v, chanbin: 4, minsamp: 4, smooth: 0}}\n",
    )
    w2.cli("run", config, ms)
    changed = _cols(ms)
    assert any(not np.array_equal(changed[c], archive[c]) for c in archive)
    capsys.readouterr()
    core_cli.main(["weightversions", str(ms), "list", "--json"])
    rows = json.loads(capsys.readouterr().out)
    assert [r["name"] for r in rows] == ["rang_original"]
    for c, v in archive.items():
        assert np.array_equal(weightversions.load(ms, "rang_original", c), v), c
    capsys.readouterr()
    core_cli.main(["weightversions", str(ms), "restore"])
    out = capsys.readouterr().out
    assert "saved the current weights as rang_restore_" in out
    now = _cols(ms)
    for c, v in archive.items():
        assert now[c].tobytes() == v.tobytes(), c
    if "WEIGHT_SPECTRUM" not in archive:  # added by the reweight: spread back
        assert np.array_equal(
            now["WEIGHT_SPECTRUM"],
            np.repeat(archive["WEIGHT"][:, None], now["WEIGHT_SPECTRUM"].shape[1], 1),
        )
    # The replaced (reweighted) values were kept too.
    backup = [n for n in weightversions.versions(ms) if n.startswith("rang_restore_")]
    assert len(backup) == 1
    assert np.array_equal(
        weightversions.load(ms, backup[0], "WEIGHT"), changed["WEIGHT"]
    )
