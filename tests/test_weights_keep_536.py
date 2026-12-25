# SPDX-License-Identifier: MIT
"""Issue #536 (research/weights-keep-536.md): the archive weights survive.
Before the first weight write of a write-back session, WEIGHT, SIGMA and the
spectra as found are saved once as weight version snel_original; later
sessions keep it; a flag-only session saves none; a failing save writes no
weight; restore (and `snel weightversions`) gives back the bytes."""

import importlib.util
import json
import shutil
from pathlib import Path

import numpy as np
import pytest
from snel import core, core_cli, core_ms, core_ms_write, core_pipeline, initweights
from snel import core_writeback as wb
from snel.formats import weightversions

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
    assert weightversions.versions(ms) == ["snel_original"]
    assert wb.read_journal(ms)["weight_backup"] == "snel_original"
    for c, v in archive.items():
        assert np.array_equal(weightversions.load(ms, "snel_original", c), v), c
    assert np.all(_cols(ms)["WEIGHT_SPECTRUM"] == 7)  # written as before
    # A second session changes the weights again; the version keeps the archive's.
    with wb.WriteBack(ms, stage="again") as w:
        w.write("WEIGHT", 0, np.full((10, 4), 9, np.float32))
    for c, v in archive.items():
        assert np.array_equal(weightversions.load(ms, "snel_original", c), v), c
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


def test_truncated_spectrum_blocks_imaging_and_writeback(ms):
    with core_ms_write.open_table(ms / "FIELD", readonly=False) as t:
        t.addrows(1)
        t.putcell("PHASE_DIR", 0, np.array([[0.0, -1.0]]))
    with core_ms.open_table(ms) as t:
        weight = t.getcol("WEIGHT").tobytes()
        nrows = t.nrows
        seq = t.columns["WEIGHT_SPECTRUM"]["manager_seq"]
    tile = ms / f"table.f{seq}_TSM1"
    assert tile.stat().st_size > 0
    tile.write_bytes(b"")
    with core_ms.open_table(ms) as t:
        assert t.iscelldefined("WEIGHT_SPECTRUM", 0)
    with pytest.raises(ValueError) as image:
        core.extension().gemclean_inputs(str(ms), "DATA", 0)
    with pytest.raises(OSError) as inspect:
        core_pipeline.inspect_ms(ms)
    with pytest.raises(OSError) as save, wb.WriteBack(ms) as w:
        w.write("WEIGHT", 0, np.zeros((1, 4), np.float32))
    for failure in (image, inspect, save):
        assert "WEIGHT_SPECTRUM" in str(failure.value)
        assert str(tile) in str(failure.value)
    assert not weightversions.versions(ms)
    # The spread check when restoring an older version without the
    # spectrum must also fail before it replaces any current weight.
    weightversions.save(
        ms, "row", lambda c, s, n: np.zeros((n, 4), np.float32), ["WEIGHT"], nrows
    )
    with pytest.raises(OSError, match="WEIGHT_SPECTRUM"):
        weightversions.restore(ms, "row")
    with core_ms.open_table(ms) as t:
        assert t.getcol("WEIGHT").tobytes() == weight


@pytest.mark.parametrize(
    "manager",
    ["TiledShapeStMan", "TiledCellStMan", "StandardStMan", "IncrementalStMan"],
)
def test_undefined_spectrum_is_unwritten(tmp_path, manager):
    ms = tmp_path / "undefined.ms"
    name = "WEIGHT_SPECTRUM"
    cols = [
        core_ms_write.makearrcoldesc(name, 0.0, ndim=2, valuetype="float"),
        core_ms_write.makearrcoldesc("DATA", 0j, shape=[2, 4]),
        core_ms_write.makearrcoldesc("WEIGHT", 0.0, shape=[4], valuetype="float"),
        core_ms_write.makescacoldesc("DATA_DESC_ID", 0),
    ]
    tile = [4, 2, 2] if manager == "TiledShapeStMan" else [4, 2]
    dm = {
        "*1": {
            "TYPE": manager,
            "NAME": "Spec",
            "COLUMNS": [name],
            "SPEC": {"DEFAULTTILESHAPE": tile} if manager.startswith("Tiled") else {},
        }
    }
    with core_ms_write.create_table(ms, cols, nrow=2, dminfo=dm) as t:
        t.putcol("DATA", np.ones((2, 2, 4), np.complex64))
        t.putcol("WEIGHT", np.ones((2, 4), np.float32))
        t.putcol("DATA_DESC_ID", np.zeros(2, np.int32))
        t.flush()
        assert not t.iscelldefined(name, 0)
        assert not wb.spectrum_populated(ms, t, name, (2, 4))
    with core_ms.open_table(ms) as t:
        assert not t.iscelldefined(name, 0)
        with pytest.raises(OSError, match="no .*array"):
            t.getcol(name, 0, 1)
        with pytest.raises(OSError, match="row 2"):
            t.iscelldefined(name, 2)
        assert not core_pipeline._weight_spectrum_state(ms, t, np.array([0, 0]), (2, 4))
        weightversions.save(ms, "before", t.getcol, ["WEIGHT", name], 2)
    assert weightversions.columns(ms, "before") == ["WEIGHT"]

    with core_ms_write.open_table(ms, readonly=False) as t:
        for row in range(2):
            t.putcell(name, row, np.ones((1, 1), np.float32))
    with core_ms.open_table(ms) as t:
        assert t.iscelldefined(name, 0)
        with pytest.raises(core_pipeline.Refused, match="WEIGHT_SPECTRUM"):
            core_pipeline._weight_spectrum_state(ms, t, np.array([0, 0]), (2, 4))
        with pytest.raises(wb.UnsupportedLayout, match="WEIGHT_SPECTRUM"):
            weightversions.save(ms, "wrong", t.getcol, ["WEIGHT", name], 2)
    assert not weightversions.exists(ms, "wrong")


def test_added_spectrum_is_not_saved_and_restore_spreads_weight(tmp_path):
    ms = w1.make_ms(tmp_path / "y.ms", 60, NCHAN)
    archive = _cols(ms)
    assert "WEIGHT_SPECTRUM" not in archive
    with wb.WriteBack(ms) as w:
        initweights.ones(w)  # data.write_weights: adds WEIGHT_SPECTRUM, writes all
    assert weightversions.columns(ms, "snel_original") == ["WEIGHT", "SIGMA"]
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
    assert [r["name"] for r in rows] == ["snel_original"]
    for c, v in archive.items():
        assert np.array_equal(weightversions.load(ms, "snel_original", c), v), c
    capsys.readouterr()
    core_cli.main(["weightversions", str(ms), "restore"])
    out = capsys.readouterr().out
    assert "saved the current weights as snel_restore_" in out
    now = _cols(ms)
    for c, v in archive.items():
        assert now[c].tobytes() == v.tobytes(), c
    if "WEIGHT_SPECTRUM" not in archive:  # added by the reweight: spread back
        assert np.array_equal(
            now["WEIGHT_SPECTRUM"],
            np.repeat(archive["WEIGHT"][:, None], now["WEIGHT_SPECTRUM"].shape[1], 1),
        )
    # The replaced (reweighted) values were kept too.
    backup = [n for n in weightversions.versions(ms) if n.startswith("snel_restore_")]
    assert len(backup) == 1
    assert np.array_equal(
        weightversions.load(ms, backup[0], "WEIGHT"), changed["WEIGHT"]
    )
