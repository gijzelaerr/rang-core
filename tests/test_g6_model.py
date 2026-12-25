# SPDX-License-Identifier: MIT
"""G6 (research/g6-predict.md): MODEL_DATA from model images through W1's
write-back, with the predictor the gemclean binary uses. The MS and the
model image are written inside the test."""

import importlib.util
import shutil
from pathlib import Path

import numpy as np
import pytest
from snel import core_model, core_ms, core_ms_write, core_writeback

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "w1_writeback", ROOT / "examples/w1_writeback.py"
)
w1 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(w1)

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)

NROW, NCHAN = 60, 8
CENTRE = (0.5, -0.6)


def make_ms(path):
    ms = w1.make_ms(path, NROW, NCHAN, flag="tiled")
    with core_ms_write.open_table(ms / "FIELD", readonly=False) as t:
        t.addrows(2)
        t.putcol("NAME", ["TGT", "OTHER"])
        t.putcol("PHASE_DIR", np.array([[list(CENTRE)], [[0.1, -1.0]]]))
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("FIELD_ID", (np.arange(NROW) % 3 == 2).astype(np.int32))
    return ms


def write_fits(path, image, scale_deg, centre):
    """A four-axis model image as gemclean writes it (FITS order [y][x])."""
    n = image.shape[0]
    cards = [
        ("SIMPLE", "T"),
        ("BITPIX", "-64"),
        ("NAXIS", "4"),
        ("NAXIS1", str(n)),
        ("NAXIS2", str(n)),
        ("NAXIS3", "1"),
        ("NAXIS4", "1"),
        ("CTYPE1", "'RA---SIN'"),
        ("CRPIX1", f"{n // 2 + 1:.1f}"),
        ("CRVAL1", f"{np.rad2deg(centre[0]):.15E}"),
        ("CDELT1", f"{-scale_deg:.15E}"),
        ("CTYPE2", "'DEC--SIN'"),
        ("CRPIX2", f"{n // 2 + 1:.1f}"),
        ("CRVAL2", f"{np.rad2deg(centre[1]):.15E}"),
        ("CDELT2", f"{scale_deg:.15E}"),
    ]
    text = "".join(f"{k:<8}= {v:>20}".ljust(80) for k, v in cards) + "END".ljust(80)
    text += " " * (-len(text) % 2880)
    data = image.astype(">f8").tobytes()
    data += b"\0" * (-len(data) % 2880)
    Path(path).write_bytes(text.encode() + data)


def model_column(ms, name="MODEL_DATA"):
    with core_ms.open_table(ms) as t:
        return t.getcol(name)


def test_a_centred_point_fills_the_parallel_hands_of_the_field(tmp_path):
    ms = make_ms(tmp_path / "x.ms")
    n = 64
    image = np.zeros((n, n))
    image[n // 2, n // 2] = 2.5
    write_fits(tmp_path / "m-model.fits", image, 2.0 / 3600, CENTRE)
    s = core_model.write_model_data(ms, tmp_path / "m", 0, stage="test")
    assert s["added"] and s["rows_selected"] == s["rows_written"] == 40
    m = model_column(ms)
    field = np.arange(NROW) % 3 == 2  # field 1 rows
    assert np.all(m[field] == 0)  # a column added here starts at zero
    t = m[~field]
    assert np.array_equal(t[..., 0], t[..., 3])
    assert np.all(t[..., 1:3] == 0)
    assert np.allclose(t[..., 0], 2.5, atol=1e-5)
    # Written through WriteBack: a flag backup and a closed journal.
    assert core_writeback.read_journal(ms)["state"] == "closed"
    # Into the existing column again: the same bits, other rows kept.
    with core_writeback.WriteBack(ms, stage="test") as w:
        w.write("MODEL_DATA", 0, np.full((NROW, NCHAN, 4), 7 + 7j, np.complex64))
    core_model.write_model_data(ms, tmp_path / "m", 0, stage="test")
    again = model_column(ms)
    assert np.array_equal(again[~field], t)
    assert np.all(again[field] == 7 + 7j)


def test_channel_range_and_centre_refusal(tmp_path):
    ms = make_ms(tmp_path / "x.ms")
    n = 32
    image = np.zeros((n, n))
    image[n // 2, n // 2] = 1.0
    for k in range(2):
        write_fits(
            tmp_path / f"m-{k:04d}-model.fits", image * (k + 1), 2.0 / 3600, CENTRE
        )
    s = core_model.write_model_data(
        ms, tmp_path / "m", 0, channels_out=2, channel_range=(2, 6), stage="test"
    )
    assert s["channels_predicted"] == 4
    m = model_column(ms)[np.arange(NROW) % 3 != 2]
    assert np.all(m[:, [0, 1, 6, 7]] == 0)
    assert np.allclose(m[:, 2:4, 0], 1.0, atol=1e-5)
    assert np.allclose(m[:, 4:6, 0], 2.0, atol=1e-5)
    write_fits(tmp_path / "far-model.fits", image, 2.0 / 3600, (0.5, -0.5))
    with pytest.raises(ValueError, match="phase centre"):
        core_model.write_model_data(ms, tmp_path / "far", 0, stage="test")


def _files(ms):
    return {
        p.relative_to(ms).as_posix(): p.read_bytes()
        for p in sorted(ms.rglob("*"))
        if p.is_file()
    }


@pytest.mark.parametrize("channel_range", [None, (2, 6)])
def test_runs_of_rows_are_written_unread_with_the_same_bytes(
    tmp_path, monkeypatch, channel_range
):
    """Issue #481: a chunk whose selected rows are consecutive is not read
    first, and only those rows are written; the MS is, file by file, the
    one the read-first path leaves."""
    ms = make_ms(tmp_path / "x.ms")
    with core_ms_write.open_table(ms, readonly=False) as t:
        # Field 0 on rows 10 to 49 but row 30: with chunks of 8 rows, [8, 16)
        # and [48, 56) hold a run that is part of the chunk, [16, 24) and
        # [32, 48) are selected wholly, [24, 32) has a gap, the rest nothing.
        field = np.ones(NROW, np.int32)
        field[10:50] = 0
        field[30] = 1
        t.putcol("FIELD_ID", field)
    n = 32
    image = np.zeros((n, n))
    image[n // 2, n // 2], image[n // 2 + 3, n // 2 - 5] = 1.5, 0.25
    write_fits(tmp_path / "m-model.fits", image, 2.0 / 3600, CENTRE)
    rng = np.random.default_rng(481)
    old = (rng.normal(size=(NROW, NCHAN, 4)) + 1j).astype(np.complex64)
    with core_writeback.WriteBack(ms, stage="test") as w:
        # Tiles of 5 rows: the runs start and end inside tiles.
        w.ensure_column("MODEL_DATA", tile=[4, NCHAN, 5])
        w.write("MODEL_DATA", 0, old)
    reads = []
    read = core_writeback.WriteBack.read

    def counted(self, name, start, n, chans=None):
        if name == "MODEL_DATA":
            reads.append(int(start))
        return read(self, name, start, n, chans=chans)

    monkeypatch.setattr(core_writeback.WriteBack, "read", counted)
    results = {}
    for arm, read_first in (("before", True), ("after", False)):
        copy = tmp_path / arm / "x.ms"
        shutil.copytree(ms, copy)
        shutil.copytree(f"{ms}.flagversions", f"{copy}.flagversions")
        reads.clear()
        s = core_model.write_model_data(
            copy, tmp_path / "m", 0, channel_range=channel_range, stage="test",
            chunk_rows=8, _read_first=read_first,
        )  # fmt: skip
        assert s["rows_written"] == 39 and not s["added"]
        results[arm] = (list(reads), model_column(copy), _files(copy))
    every = [8, 16, 24, 32, 40, 48]
    assert results["before"][0] == every
    # A gap in the rows, or a channel without a model image (its old cells
    # are kept): the chunk is read.
    assert results["after"][0] == ([24] if channel_range is None else every)
    before, after = results["before"][1], results["after"][1]
    assert before.tobytes() == after.tobytes()
    kept = field == 1
    assert np.array_equal(after[kept], old[kept])
    assert not np.array_equal(after[~kept], old[~kept])
    assert results["before"][2].keys() == results["after"][2].keys()
    for name, data in results["before"][2].items():
        assert data == results["after"][2][name], name


def test_an_added_column_is_unchanged_by_481(tmp_path):
    """A column added by the call is initialised in one pass either way."""
    n = 32
    image = np.zeros((n, n))
    image[n // 2, n // 2] = 1.0
    write_fits(tmp_path / "m-model.fits", image, 2.0 / 3600, CENTRE)
    files = []
    for arm, read_first in (("before", True), ("after", False)):
        ms = make_ms(tmp_path / arm / "x.ms")
        s = core_model.write_model_data(
            ms, tmp_path / "m", 0, stage="test", chunk_rows=8, _read_first=read_first
        )
        assert s["added"]
        files.append(_files(ms))
    assert files[0] == files[1]


@pytest.mark.parametrize("model", [False, True])
def test_a_refused_prediction_leaves_the_ms_unchanged(tmp_path, monkeypatch, model):
    """Issue #655: for the options, the rows or the channels, before the
    session opens (no column, journal or flag backup), also with no row."""
    ms = make_ms(tmp_path / "x.ms")
    n = 32
    image = np.zeros((n, n))
    image[n // 2, n // 2] = 1.0
    write_fits(tmp_path / "m-model.fits", image, 2.0 / 3600, CENTRE)
    if model:
        core_model.write_model_data(ms, tmp_path / "m", 0, stage="test")

    def refused(match, **kw):
        # The MS and what lies beside it (the flag backup).
        before = _files(tmp_path)
        with pytest.raises(ValueError, match=match):
            core_model.write_model_data(ms, tmp_path / "m", 0, stage="test", **kw)
        assert _files(tmp_path) == before

    assert not len(core_model.selected_rows(ms, 0, scans=[99]))
    refused("no appropriate kernel", epsilon=1e-30)
    refused("no appropriate kernel", epsilon=1e-30, scans=[99])
    # An odd image, for a model and for an empty one.
    good = (tmp_path / "m-model.fits").read_bytes()
    for value in (1.0, 0.0):
        write_fits(tmp_path / "m-model.fits", np.full((33, 33), value), 0.01, CENTRE)
        refused("must be even")
        refused("must be even", scans=[99])
    (tmp_path / "m-model.fits").write_bytes(good)
    # Too many w-planes, in the last block only.
    monkeypatch.setattr(core_model._core, "gemclean_block_rows", lambda nchan: 16)
    last = int(core_model.selected_rows(ms, 0)[-1])
    with core_ms_write.open_table(ms, readonly=False) as t:
        uvw = t.getcol("UVW")
        far = uvw.copy()
        far[last, 2] = 1e14
        t.putcol("UVW", far)
    refused("too many w planes")
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("UVW", uvw)
    with core_ms_write.open_table(ms / "SPECTRAL_WINDOW", readonly=False) as t:
        t.putcol("CHAN_FREQ", t.getcol("CHAN_FREQ")[:, ::-1])
    refused("ascending order")
