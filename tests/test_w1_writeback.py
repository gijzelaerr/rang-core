# SPDX-License-Identifier: MIT
"""W1 write-back (research/w1-writeback.md): columns added and initialised as
CASA's clearcal leaves them, flags backed up and restored exactly, and an
interrupted write (SIGKILL) leaves the original flags recoverable. The MSs
are written by the core writer inside each test, so nothing here skips for
want of data."""

import importlib.util
import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import numpy as np
import pytest
from rang import core_ms, core_ms_write
from rang import core_writeback as wb
from rang.formats import _aipsio, flagversions

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "w1_writeback", ROOT / "examples/w1_writeback.py"
)
w1 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(w1)

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


@pytest.fixture(params=["ssm", "tiled"])
def ms(request, tmp_path):
    return w1.make_ms(tmp_path / "x.ms", 150, 16, flag=request.param)


def test_columns_added_as_clearcal_and_flags_round_trip(ms):
    before = w1.hashes(ms)
    rng = np.random.default_rng(2)
    with wb.WriteBack(ms, stage="test", chunk_rows=64) as w:
        assert w.ensure_column("MODEL_DATA") and w.ensure_column("CORRECTED_DATA")
        assert w.ensure_column("WEIGHT_SPECTRUM")
        for start, n in w.chunks():
            w.write_flags(start, rng.random((n, 16, 4)) < 0.5, rng.random(n) < 0.5)
    journal = wb.read_journal(ms)
    assert journal["state"] == "closed" and journal["initialising"] == []
    assert flagversions.versions(ms)[0][0] == "rang_original"
    with core_ms.open_table(ms) as t:
        data, model = t.getcol("DATA"), t.getcol("MODEL_DATA")
        assert np.array_equal(t.getcol("CORRECTED_DATA"), data)
        assert np.all(model[..., [0, 3]] == 1) and np.all(model[..., [1, 2]] == 0)
        spectrum = t.getcol("WEIGHT_SPECTRUM")
        assert np.array_equal(spectrum, np.repeat(t.getcol("WEIGHT")[:, None], 16, 1))
        cols = t.columns
    for name, manager in (
        ("MODEL_DATA", "TiledModel"),
        ("CORRECTED_DATA", "TiledCorrected"),
    ):
        assert cols[name]["manager_type"] == "TiledShapeStMan"
        assert cols[name]["manager_name"] == manager
        assert cols[name]["dtype"] == "complex64" and cols[name]["shape"] == [4, 16]
    desc = _aipsio.column_descriptions(ms)
    assert desc["CORRECTED_DATA"]["keywords"] == {"UNIT": "Jy"}
    assert desc["MODEL_DATA"]["keywords"] == {}
    assert desc["CORRECTED_DATA"]["comment"] == "The data column"
    for col, h in before.items():
        if col not in ("FLAG", "FLAG_ROW"):
            assert w1.hashes(ms)[col] == h, col
    assert w1.sha(ms, "FLAG") != before["FLAG"]
    assert wb.restore_flags(ms, chunk_rows=37) == 150
    assert w1.sha(ms, "FLAG") == before["FLAG"]
    assert w1.sha(ms, "FLAG_ROW") == before["FLAG_ROW"]


def test_existing_columns_are_kept_and_backup_not_retaken(ms):
    with wb.WriteBack(ms) as w:
        w.ensure_column("CORRECTED_DATA")
        w.write("CORRECTED_DATA", 0, np.full((10, 16, 4), 3 + 1j, np.complex64))
        w.write_flags(0, np.ones((150, 16, 4), bool))
    saved = flagversions.load(ms, "rang_original")
    with wb.WriteBack(ms) as w:
        assert w.ensure_column("CORRECTED_DATA") is False
        with pytest.raises(ValueError):
            w.write("CORRECTED_DATA", 0, np.zeros((2, 8, 4), np.complex64))
        with pytest.raises(ValueError):
            w.write("NO_SUCH", 0, np.zeros((2, 16, 4), np.complex64))
    assert len(flagversions.versions(ms)) == 1
    again = flagversions.load(ms, "rang_original")
    assert all(np.array_equal(a, b) for a, b in zip(saved, again))
    with core_ms.open_table(ms) as t:
        assert np.all(t.getcol("CORRECTED_DATA", 0, 10) == 3 + 1j)


def _tiled_headers(ms):
    """{name: (file id, bytes)} of the tiled managers' header files."""
    out = {}
    for p in sorted(Path(ms).glob("table.f*")):
        if "_" not in p.name and b"Tiled" in p.read_bytes()[:64]:
            out[p.name] = (os.stat(p).st_ino, p.read_bytes())
    return out


def test_chunk_writes_do_not_replace_unchanged_tiled_headers(ms):
    """Issue #497: every flush replaced each written tiled manager's header
    file by a rename, its bytes unchanged; on Windows a process opening the
    MS meanwhile (a worker of a process pool) could find no header file. A
    header is now replaced only when its bytes change."""
    with wb.WriteBack(ms, chunk_rows=10) as w:
        assert w.ensure_column("CORRECTED_DATA", init="deferred")
        w.write("CORRECTED_DATA", 0, np.ones((10, 16, 4), np.complex64))
        w.write_flags(0, np.ones((10, 16, 4), bool))
        before = _tiled_headers(ms)
        assert before  # CORRECTED_DATA's at least
        for start in range(10, 150, 10):
            w.write("CORRECTED_DATA", start, np.ones((10, 16, 4), np.complex64))
            w.write_flags(start, np.ones((10, 16, 4), bool))
            assert _tiled_headers(ms) == before
        w.initialised("CORRECTED_DATA")
    with core_ms.open_table(ms) as t:
        assert np.all(t.getcol("CORRECTED_DATA") == 1)
        assert t.getcol("FLAG").all()


def test_a_version_renamed_but_not_listed_is_listed_on_the_next_save(ms):
    """E5-42 (WB-10): a kill between the rename of `flags.<name>` and its list
    line leaves a complete, unlisted version. The next save of the same flags
    lists it; a save of other flags is still refused."""
    path = flagversions.save(ms, "v1", comment="first")
    listing = flagversions.root(ms) / flagversions.LIST
    listing.write_text("", encoding="utf-8")  # as if killed before the line
    assert not flagversions.exists(ms, "v1")
    assert flagversions.save(ms, "v1", comment="first") == path
    assert flagversions.versions(ms) == [("v1", "first")]
    listing.write_text("", encoding="utf-8")
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("FLAG", ~t.getcol("FLAG", 0, 1), 0)
    with pytest.raises(ValueError, match="remove it first"):
        flagversions.save(ms, "v1")


def test_a_version_save_reads_the_ms_flag_once(ms, monkeypatch):
    """Issue #249: the save reads each chunk of the MS's FLAG once; the
    read-back after the close compares the version with digests of what was
    written, and still refuses a version that reads back differently."""
    reads = []
    getcol = core_ms.Table.getcol

    def counted(self, name, *args, **kwargs):
        if self.path == ms and name == "FLAG":
            reads.append(args)
        return getcol(self, name, *args, **kwargs)

    monkeypatch.setattr(core_ms.Table, "getcol", counted)
    flagversions.save(ms, "v1", chunk_rows=64)
    # the row-0 shape probe, then rows 0-63, 64-127, 128-149
    assert reads == [(0, 1), (0, 64), (64, 64), (128, 22)]
    flag, row = flagversions.load(ms, "v1")
    with core_ms.open_table(ms) as t:
        assert np.array_equal(flag, t.getcol("FLAG"))
        assert np.array_equal(row, t.getcol("FLAG_ROW"))

    def corrupt(self, name, *args, **kwargs):
        out = getcol(self, name, *args, **kwargs)
        if self.path.name.endswith(flagversions.PARTIAL) and name == "FLAG":
            out = out.copy()
            out[0, 0, 0] = ~out[0, 0, 0]
        return out

    monkeypatch.setattr(core_ms.Table, "getcol", corrupt)
    with pytest.raises(RuntimeError, match="read back differently"):
        flagversions.save(ms, "v2", chunk_rows=64)
    assert not flagversions.exists(ms, "v2")


def test_a_version_saved_on_threads_is_byte_identical(ms, monkeypatch):
    """Issue #467: on threads, each chunk of the MS's FLAG is read once, in
    row parts, the next chunk while this one is written, and the read-back
    runs per part. The version's files are byte for byte those of a save on
    one thread, and a part that reads back differently is refused."""
    rng = np.random.default_rng(467)
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("FLAG", rng.random((150, 16, 4)) < 0.3, 0)
        t.putcol("FLAG_ROW", rng.random(150) < 0.1, 0)
    monkeypatch.setattr(flagversions, "PART_ROWS", 8)
    top = flagversions.root(ms)

    def files():
        return {
            p.relative_to(top).as_posix(): p.read_bytes()
            for p in top.rglob("*")
            if p.is_file()
        }

    monkeypatch.setattr(flagversions, "_threads", lambda: 1)
    flagversions.save(ms, "v1", chunk_rows=64)
    one = files()
    shutil.rmtree(top)
    reads = []
    getcol = core_ms.Table.getcol

    def counted(self, name, *args, **kwargs):
        if self.path == ms and name == "FLAG":
            reads.append(args)
        return getcol(self, name, *args, **kwargs)

    monkeypatch.setattr(core_ms.Table, "getcol", counted)
    monkeypatch.setattr(flagversions, "_threads", lambda: 3)
    flagversions.save(ms, "v1", chunk_rows=64)
    assert files() == one
    # the row-0 shape probe, then each chunk in three parts (a third of its
    # rows, rounded up to a multiple of 8)
    assert sorted(reads) == [
        (0, 1), (0, 24), (24, 24), (48, 16), (64, 24), (88, 24), (112, 16),
        (128, 8), (136, 8), (144, 6),
    ]  # fmt: skip

    def corrupt(self, name, *args, **kwargs):
        out = getcol(self, name, *args, **kwargs)
        start, n = args
        partial = self.path.name.endswith(flagversions.PARTIAL)
        if partial and name == "FLAG" and start <= 100 < start + n:
            out = out.copy()
            out[100 - start, 0, 0] = ~out[100 - start, 0, 0]
        return out

    monkeypatch.setattr(core_ms.Table, "getcol", corrupt)
    with pytest.raises(RuntimeError, match="rows 88-111 read back differently"):
        flagversions.save(ms, "v2", chunk_rows=64)
    assert not flagversions.exists(ms, "v2")


def test_a_version_is_synced_before_its_rename(ms, monkeypatch):
    """Issue #467: every file of a version (tile files, table.dat,
    table.lock, ...) is fsynced before the version is renamed into place,
    and the list line after it."""
    events = []
    fsync, replace = os.fsync, os.replace

    def spy_fsync(fd):
        st = os.fstat(fd)
        events.append(("fsync", (st.st_dev, st.st_ino)))
        return fsync(fd)

    def spy_replace(src, dst):
        files = [p for p in Path(src).rglob("*") if p.is_file()]
        ids = {(p.stat().st_dev, p.stat().st_ino) for p in files}
        events.append(("replace", ids, len(files)))
        return replace(src, dst)

    monkeypatch.setattr(flagversions.os, "fsync", spy_fsync)
    monkeypatch.setattr(flagversions.os, "replace", spy_replace)
    flagversions.save(ms, "v1", chunk_rows=64)
    at = next(i for i, e in enumerate(events) if e[0] == "replace")
    ids, nfiles = events[at][1], events[at][2]
    assert nfiles >= 5  # table.dat, table.f0, table.f0_TSM1, table.f1, ...
    synced = {e[1] for e in events[:at] if e[0] == "fsync"}
    assert ids <= synced
    listing = (flagversions.root(ms) / flagversions.LIST).stat()
    after = {e[1] for e in events[at + 1 :] if e[0] == "fsync"}
    assert (listing.st_dev, listing.st_ino) in after


def test_failed_session_refuses_until_restored(ms):
    f0 = w1.sha(ms, "FLAG")
    with pytest.raises(RuntimeError, match="boom"), wb.WriteBack(ms) as w:
        w.write_flags(0, np.ones((150, 16, 4), bool))
        raise RuntimeError("boom")
    assert wb.read_journal(ms)["state"] == "failed"
    with pytest.raises(wb.InterruptedWriteBack, match="restore_flags"):
        wb.WriteBack(ms).begin()
    with wb.WriteBack(ms, on_interrupted="restore") as w:
        assert w.read("FLAG", 0, 150).sum() < 150 * 64
    assert w1.sha(ms, "FLAG") == f0


def test_two_spectral_windows_of_different_widths_are_refused(tmp_path):
    ms = w1.make_ms(tmp_path / "x.ms", 12, 8)
    with core_ms_write.open_table(ms / "SPECTRAL_WINDOW", readonly=False) as s:
        s.addrows(1)
        s.putcell("CHAN_FREQ", 1, np.arange(4.0))
        s.putcol("NUM_CHAN", np.array([4], np.int32), 1)
    with core_ms_write.open_table(ms / "DATA_DESCRIPTION", readonly=False) as d:
        d.addrows(1)
        d.putcol("SPECTRAL_WINDOW_ID", np.array([1], np.int32), 1)
        d.putcol("POLARIZATION_ID", np.array([0], np.int32), 1)
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("DATA_DESC_ID", np.array([1], np.int32), 5)
    with pytest.raises(wb.UnsupportedLayout, match="one cell shape.*split"):
        wb.WriteBack(ms).begin()
    assert not flagversions.root(ms).exists()


CHILD = textwrap.dedent(
    """
    import os, signal, sys
    import numpy as np
    from rang import core_writeback as wb
    ms, when, count = sys.argv[1], sys.argv[2], int(sys.argv[3])
    seen = []
    def kill():
        if os.name == "nt":  # no SIGKILL: exit at once, no cleanup (E5-43)
            os._exit(9)
        os.kill(os.getpid(), signal.SIGKILL)
    def hook(event, column, start, n):
        if event == when and column in ("FLAG", "CORRECTED_DATA"):
            seen.append(start)
            if len(seen) == count:
                kill()
    with wb.WriteBack(ms, chunk_rows=32, on_chunk=hook) as w:
        w.ensure_column("MODEL_DATA")
        w.ensure_column("CORRECTED_DATA")
        nchan, ncorr = w.cell
        for start, n in w.chunks():
            w.write_flags(start, np.ones((n, nchan, ncorr), bool), np.ones(n, bool))
    """
)


@pytest.mark.parametrize(
    "when,count",
    [("flushed", 6), ("written", 7), ("backup", 2), ("init", 3)],
    ids=["after-flush", "before-flush", "during-backup", "during-init"],
)
def test_sigkill_leaves_original_flags_recoverable(tmp_path, when, count):
    ms = w1.make_ms(tmp_path / "x.ms", 150, 16, flag="tiled")
    f0, r0 = w1.sha(ms, "FLAG"), w1.sha(ms, "FLAG_ROW")
    child = tmp_path / "child.py"
    child.write_text(CHILD)
    event = "flushed" if when == "init" else when
    # "init": the third flushed chunk of CORRECTED_DATA's initialisation;
    # MODEL_DATA's chunks do not count (the hook counts FLAG and
    # CORRECTED_DATA only), and FLAG is written after both columns.
    p = subprocess.run(
        [sys.executable, str(child), str(ms), event, str(count)], check=False
    )
    # SIGKILL on POSIX; os._exit(9) on Windows, where the table lock is a no-op.
    assert p.returncode == (9 if os.name == "nt" else -9)
    with core_ms.open_table(ms) as t:  # the MS still opens
        assert t.nrows == 150
        t.getcol("FLAG")
    if when == "backup":
        assert flagversions.versions(ms) == []
        assert wb.read_journal(ms) is None
        assert w1.sha(ms, "FLAG") == f0
        with wb.WriteBack(ms) as w:  # a rerun takes the backup afresh
            pass
        assert flagversions.versions(ms)[0][0] == "rang_original"
        assert w1.sha(ms, "FLAG") == f0
        return
    journal = wb.read_journal(ms)
    assert journal["state"] == "open"
    if when == "init":
        assert journal["initialising"] == ["CORRECTED_DATA"]
        assert w1.sha(ms, "FLAG") == f0
    else:
        assert w1.sha(ms, "FLAG") != f0  # the kill landed after a FLAG write
    if when != "init":
        with pytest.raises(wb.InterruptedWriteBack):
            wb.WriteBack(ms).begin()
    else:
        # E5-22 (v0.3.0, research/v030-review.md): the killed session wrote
        # no FLAG, so the next one is not refused; the half-initialised
        # column is initialised again.
        assert "FLAG" not in journal["written"]
        with wb.WriteBack(ms) as w:
            assert w.ensure_column("CORRECTED_DATA") is False  # re-initialised
        with core_ms.open_table(ms) as t:
            assert np.array_equal(t.getcol("CORRECTED_DATA"), t.getcol("DATA"))
        assert wb.read_journal(ms)["initialising"] == []
    wb.restore_flags(ms)
    assert w1.sha(ms, "FLAG") == f0 and w1.sha(ms, "FLAG_ROW") == r0
    assert wb.read_journal(ms)["state"] in ("restored", "closed")
    with wb.WriteBack(ms):
        pass


def test_column_descriptions_read_typed_keywords(tmp_path):
    ms = w1.make_ms(tmp_path / "x.ms", 6, 4)
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcolkeyword("DATA", "RANG_I", np.int32(3))
        t.putcolkeyword("DATA", "RANG_F", np.float32(1.5))
        t.putcolkeyword("DATA", "RANG_A", np.array([1.0, 2.0]))
    kw = _aipsio.column_descriptions(ms)["DATA"]["keywords"]
    assert kw["UNIT"] == "Jy"
    assert kw["RANG_I"].dtype == np.int32 and kw["RANG_I"] == 3
    assert kw["RANG_F"].dtype == np.float32
    assert np.array_equal(kw["RANG_A"], [1.0, 2.0])
    assert (
        _aipsio.column_descriptions(ms)["TIME"]["keywords"]["MEASINFO"]["type"]
        == "epoch"
    )
