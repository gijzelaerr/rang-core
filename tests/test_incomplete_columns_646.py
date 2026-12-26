# SPDX-License-Identifier: MIT
"""Issue #646: a step that stops in the middle of a column leaves it marked,
and nothing reads the half-written rows until a step has written them again."""

import importlib.util
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from snel import (
    applycal,
    cal_selfcal,
    calmodels,
    core_ms,
    core_ms_write,
    core_pipeline,
    core_writeback,
    gemclean,
    initweights,
    line,
    reweight,
)
from snel.formats import quartical_store

_spec = importlib.util.spec_from_file_location(
    "c4b_applycal", Path(__file__).with_name("test_c4b_applycal.py")
)
c4b = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(c4b)

Incomplete = core_writeback.IncompleteColumn
CHUNK = 13


def _apply(ms, table, **kwargs):
    return applycal.applycal(ms, [table], chunk_rows=CHUNK, **kwargs)


def _failing_write(monkeypatch, column, row=2 * CHUNK):
    """The first write of `column` at or past row `row` fails."""
    putcol = core_ms_write.Table.putcol

    def put(self, name, values, startrow=0, nrow=-1):
        if name == column and startrow >= row:
            raise OSError("disk full")
        return putcol(self, name, values, startrow, nrow)

    monkeypatch.setattr(core_ms_write.Table, "putcol", put)


def _tile_file(ms, column, size):
    """The storage file of `column`: the largest one, which holds DATA."""
    files = [p for p in ms.glob("table.f*") if p.stat().st_size >= size]
    (found,) = files
    return found


@pytest.mark.parametrize("calwt", [False, True])
def test_a_truncated_data_file_stops_every_reader(tmp_path, monkeypatch, calwt):
    monkeypatch.setattr(c4b, "NCHAN", 128)
    whole, ms = (c4b.make_ms(tmp_path / n) for n in ("whole.ms", "x.ms"))
    table = c4b.two_field(ms)
    _apply(whole, table, calwt=calwt)
    path = _tile_file(ms, "DATA", c4b.NROW * 128 * 4 * 8)
    data = path.read_bytes()
    path.write_bytes(data[: len(data) // 2])
    with pytest.raises(OSError):
        _apply(ms, table, calwt=calwt)
    path.write_bytes(data)
    columns = ["CORRECTED_DATA", *["WEIGHT"] * calwt]
    for name in columns:
        with pytest.raises(Incomplete, match=f"{name} is only partly written"):
            c4b.column(ms, name)
    assert gemclean.main(["-name", str(tmp_path / "i"), str(ms)]) == 2
    with pytest.raises(core_pipeline.StageFailed, match="only partly written"):
        argv = ["gemclean", "-data-column", "CORRECTED_DATA", str(ms)]
        core_pipeline.run_gemclean("gemclean", argv, tmp_path / "log")
    # The same step again, run to its end, clears the mark.
    core_writeback.restore_flags(ms)
    _apply(ms, table, calwt=calwt)
    for name in (*columns, "FLAG"):
        assert np.array_equal(c4b.column(ms, name), c4b.column(whole, name))


@pytest.mark.parametrize("name", ["SIGMA", "WEIGHT"])
def test_unreadable_weights_stop_before_the_first_write(tmp_path, monkeypatch, name):
    ms = c4b.make_ms(tmp_path / "x.ms")
    table = c4b.two_field(ms)
    getcol = core_ms_write.Table.getcol

    def read(self, column, startrow=0, nrow=-1, *args, **kwargs):
        if column == name and startrow + nrow > 100:
            raise OSError("short read")
        return getcol(self, column, startrow, nrow, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(core_ms_write.Table, "getcol", read)
        with pytest.raises(OSError, match="short read"):
            _apply(ms, table, calwt=True)
    with core_ms.open_table(ms) as t:
        assert "CORRECTED_DATA" not in t.colnames()
    assert not core_writeback.incomplete_columns(core_writeback.read_journal(ms))


def test_only_the_rows_of_the_step_are_refused(tmp_path, monkeypatch):
    ms = c4b.make_ms(tmp_path / "x.ms")
    table = c4b.two_field(ms)
    _apply(ms, table)
    want = c4b.column(ms, "CORRECTED_DATA")
    with monkeypatch.context() as m:
        _failing_write(m, "CORRECTED_DATA")
        with pytest.raises(OSError, match="disk full"):
            _apply(ms, table, field="TGT")
    core_writeback.restore_flags(ms)
    field = c4b.column(ms, "FIELD_ID")
    cal, tgt = np.flatnonzero(field == 0), np.flatnonzero(field == 1)
    args = ["-data-column", "CORRECTED_DATA", "-field"]
    with core_ms.open_table(ms) as t:
        assert np.array_equal(t.getcol_rows("CORRECTED_DATA", cal), want[cal])
        with pytest.raises(Incomplete, match=r"field ids \[1\]"):
            t.getcol_rows("CORRECTED_DATA", tgt[-1:])
    gemclean.require_complete([*args, "0", ms])
    with pytest.raises(Incomplete):
        gemclean.require_complete([*args, "1", ms])
    other = c4b.make_ms(tmp_path / "other.ms")
    for several in ([ms, other], [other, ms]):  # imaged together
        gemclean.require_complete([*args, "0", *several])
        with pytest.raises(Incomplete, match="x.ms"):
            gemclean.require_complete([*args, "1", *several])
    # Another field's step neither clears the mark nor is stopped by it.
    _apply(ms, table, field="CAL")
    with pytest.raises(Incomplete):
        c4b.column(ms, "CORRECTED_DATA")
    # A step that starts from the old values is refused before it writes.
    with pytest.raises(Incomplete):
        line.subtract_model(ms, model="CORRECTED_DATA")
    _apply(ms, table)
    assert np.array_equal(c4b.column(ms, "CORRECTED_DATA"), want)


def _identity(ms):
    with core_ms.open_table(ms) as t:
        rows = np.flatnonzero(t.getcol("FIELD_ID") == 1)
    freq = np.linspace(1e9, 1.1e9, c4b.NCHAN)
    return cal_selfcal.identity(rows, 1, c4b.NANT, freq)


def _selfcal(ms):
    sol = _identity(ms)
    with core_writeback.WriteBack(ms, stage="selfcal", chunk_rows=CHUNK) as w:
        cal_selfcal.apply(w, sol, input_column="DATA", output_column="CORRECTED_DATA")


def _reweight(ms):
    settings = reweight.Settings(mode="stokes_v", chanbin=4, minsamp=4, smooth=0)
    rows = np.flatnonzero(c4b.column(ms, "FIELD_ID") == 1)
    with core_writeback.WriteBack(ms, stage="apply", chunk_rows=CHUNK) as w:
        reweight.stage(w, rows, settings, CHUNK)


def _copy(ms):
    with core_writeback.WriteBack(ms, stage="selfcal", chunk_rows=CHUNK) as w:
        core_pipeline._copy_column(w, "DATA", "MODEL_DATA")


def _setjy(ms):
    spec = calmodels.Manual(2.0, 1e9, ())
    calmodels.set_model(ms, "TGT", spec, chunk_rows=CHUNK)


def _ones(ms):
    with core_writeback.WriteBack(ms, stage="apply", chunk_rows=CHUNK) as w:
        initweights.ones(w)


def _subtract(ms):
    line.subtract_model(ms, chunk_rows=CHUNK)


@pytest.mark.parametrize(
    "step, column",
    [
        (_selfcal, "CORRECTED_DATA"),
        (_reweight, "WEIGHT_SPECTRUM"),
        (_reweight, "WEIGHT"),
        (_copy, "MODEL_DATA"),
        (_setjy, "MODEL_DATA"),
        (_ones, "WEIGHT"),
        (_ones, "SIGMA"),
        (_ones, "WEIGHT_SPECTRUM"),
        (_subtract, "CORRECTED_DATA"),
        (core_writeback.restore_weights, "WEIGHT"),
    ],
)
def test_every_step_marks_the_column_it_rewrites(tmp_path, monkeypatch, step, column):
    ms = c4b.make_ms(tmp_path / "x.ms")
    _apply(ms, c4b.two_field(ms), calwt=True)
    with core_writeback.WriteBack(ms) as w:
        w.ensure_column("MODEL_DATA")
        w.ensure_column("WEIGHT_SPECTRUM")
    row = 0 if step is core_writeback.restore_weights else 2 * CHUNK
    chunks = core_writeback.WriteBack.chunk_rows
    monkeypatch.setattr(
        core_writeback.WriteBack, "chunk_rows", lambda s: min(CHUNK, chunks(s))
    )
    with monkeypatch.context() as m:
        _failing_write(m, column, row)
        with pytest.raises(OSError, match="disk full"):
            step(ms)
    journal = core_writeback.read_journal(ms)
    if core_writeback.flags_unfinished(journal):
        core_writeback.restore_flags(ms, journal["flag_backup"])
    with pytest.raises(Incomplete, match=f"{column} is only partly written"):
        c4b.column(ms, column)
    step(ms)
    c4b.column(ms, column)
    assert not core_writeback.incomplete_columns(core_writeback.read_journal(ms))


def _complex_store(ms, path):
    """A `complex` term solved on field 1: one gain per antenna and hand."""
    rows = np.flatnonzero(c4b.column(ms, "FIELD_ID") == 1)
    scan = np.unique(c4b.column(ms, "SCAN_NUMBER")[rows])
    assert len(scan) == 1
    freq = c4b.column(ms / "SPECTRAL_WINDOW", "CHAN_FREQ")[0]
    _, _, gain_time, gain_freq = core_pipeline.solution_grid(
        np.sort(c4b.column(ms, "TIME")[rows]), c4b.NCHAN, freq, 100, c4b.NCHAN
    )
    gains = np.zeros((1, 1, c4b.NANT, 1, 2, 2), complex)
    gains[..., 0, 0] = gains[..., 1, 1] = 1.5 + 0.1 * np.arange(c4b.NANT)[:, None]
    part = quartical_store.complex_partition(
        gains,
        np.zeros((1, 1, c4b.NANT, 1), np.int8),
        gain_time,
        gain_freq,
        [f"m{a:03d}" for a in range(c4b.NANT)],
        name="G",
        field_id=1,
        field_name="TGT",
        scan=int(scan[0]),
        ddid=0,
    )
    quartical_store.write({"G": [part]}, path)
    return path


@pytest.mark.parametrize("chained", [False, True])
def test_a_complex_apply_that_stops_is_not_built_on(tmp_path, monkeypatch, chained):
    """The first term reads DATA and can run again; a chained one reads the
    column it writes, so its second run would correct the first rows twice."""
    whole, ms = (c4b.make_ms(tmp_path / n) for n in ("whole.ms", "x.ms"))
    store = _complex_store(ms, tmp_path / "gains.qc")

    def term(ms, source):
        applycal.apply_complex(
            ms, store, "G", (100, c4b.NCHAN), chunk_rows=CHUNK, input_column=source
        )

    last = "CORRECTED_DATA" if chained else "DATA"
    for path in (whole, ms):
        term(path, "DATA")
    term(whole, last)
    with monkeypatch.context() as m:
        _failing_write(m, "CORRECTED_DATA")
        with pytest.raises(OSError, match="disk full"):
            term(ms, last)
    core_writeback.restore_flags(ms)
    with pytest.raises(Incomplete):
        c4b.column(ms, "CORRECTED_DATA")
    if chained:
        with pytest.raises(Incomplete):
            term(ms, last)
        term(ms, "DATA")
    term(ms, last)
    want = c4b.column(whole, "CORRECTED_DATA")
    assert np.array_equal(c4b.column(ms, "CORRECTED_DATA"), want)


_WRITER = """
import sys
from snel import core_ms_write
try:
    core_ms_write.open_table(sys.argv[1], readonly=False, lock_attempts=1, lock_wait=0)
except OSError as exc:
    print("locked" if "locked" in str(exc) else exc)
else:
    print("opened")
"""


def test_an_apply_keeps_the_callers_lock(tmp_path, monkeypatch):
    ms = c4b.make_ms(tmp_path / "x.ms")
    table = c4b.two_field(ms)

    def other_writer():
        argv = [sys.executable, "-c", _WRITER, str(ms)]
        done = subprocess.run(argv, check=False, capture_output=True, text=True)
        return done.stdout.strip()

    seen, ms_info = [], applycal.ms_info

    def after_layout(path):
        seen.append(other_writer())
        return ms_info(path)

    monkeypatch.setattr(applycal, "ms_info", after_layout)
    with core_writeback.WriteBack(ms) as w:
        assert other_writer() == "locked"
        applycal.applycal_groups(
            ms,
            [{"gaintable": [table], "calwt": True}],
            session=w,
            tap=lambda *_: seen.append(other_writer()),
        )
        seen.append(other_writer())
    assert seen and set(seen) == {"locked"}
    assert other_writer() == "opened"
