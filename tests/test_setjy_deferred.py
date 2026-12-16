# SPDX-License-Identifier: MIT
"""Byte-identity, chunk-I/O count, and journal-recovery tests for
`setjy-deferred` (`rang.calmodels.set_model` deferred `MODEL_DATA`
initialisation and full-chunk read elision)."""

import shutil

import numpy as np
import pytest
from rang import calmodels, core_ms, core_ms_write
from rang import core_writeback as wb
from rang.formats import sky
from test_calmodels import FIELDS, make_ms, read

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


def _make_blocked_ms(path, rows_per_field=24, nchan=32, corr=None):
    """MS with contiguous field scans (0..23 field 0, 24..47 field 1, 48..71
    field 2) so `chunk_rows=16` exercises wholly-selected, partially-selected,
    and wholly-unselected chunks."""
    nrow = rows_per_field * len(FIELDS)
    ms = make_ms(path, nrow=nrow, nchan=nchan, corr=corr)
    fid = np.repeat(np.arange(len(FIELDS), dtype=np.int32), rows_per_field)
    rng = np.random.default_rng(789)
    data = (
        rng.standard_normal((nrow, nchan, 4))
        + 1j * rng.standard_normal((nrow, nchan, 4))
    ).astype(np.complex64)
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("FIELD_ID", fid)
        t.putcol("DATA", data)
    return ms


def _ref_set_model_eager(ms, fields_sel, spec, *, column="MODEL_DATA", chunk_rows=None):
    """Reference `set_model` behaviour with upfront `ensure_column` unity fill
    before rewriting selected rows."""
    init = "default" if column in wb.DEFAULT_INIT else "unity"
    with wb.WriteBack(ms, stage="setjy") as w:
        added = bool(w.ensure_column(column, init=init))
        r = calmodels.set_model(
            ms, fields_sel, spec, column=column, chunk_rows=chunk_rows, session=w
        )
    r = dict(r)
    r["column_added"] = added
    return r


@pytest.mark.parametrize("corr", [None, [5, 6, 7, 8]])
@pytest.mark.parametrize("column", ["MODEL_DATA", "MODEL_CUSTOM"])
def test_fresh_column_writes_once_per_chunk_without_reading_model(
    tmp_path, corr, column
):
    src = _make_blocked_ms(tmp_path / "src.ms", rows_per_field=24, nchan=32, corr=corr)
    got_ms = tmp_path / "got.ms"
    ref_ms = tmp_path / "ref.ms"
    shutil.copytree(src, got_ms)
    shutil.copytree(src, ref_ms)

    spec = {"standard": "SR2016"}
    reads, writes = [], []

    def on_chunk(kind, name, start, n):
        if kind == "written" and name == column:
            writes.append((start, n))

    with wb.WriteBack(got_ms, stage="setjy", on_chunk=on_chunk) as w:
        real_read = w.read

        def watched_read(name, start, n, chans=None):
            if name == column:
                reads.append((start, n))
            return real_read(name, start, n, chans=chans)

        w.read = watched_read
        got_receipt = calmodels.set_model(
            got_ms, "J1939-6342", spec, column=column, chunk_rows=16, session=w
        )

    ref_receipt = _ref_set_model_eager(
        ref_ms, "J1939-6342", spec, column=column, chunk_rows=16
    )
    assert got_receipt["column_added"] is True
    assert got_receipt["fields"] == ref_receipt["fields"]
    # Zero reads of the newly added model column, and each chunk written exactly once (5 chunks for 72 rows at chunk_rows=16).
    assert reads == []
    assert writes == [(0, 16), (16, 16), (32, 16), (48, 16), (64, 8)]
    assert read(got_ms, column).tobytes() == read(ref_ms, column).tobytes()
    journal = wb.read_journal(got_ms)
    assert journal["state"] == "closed" and journal["initialising"] == []


def test_existing_column_skips_reads_on_wholly_selected_and_unselected_chunks(tmp_path):
    ms = _make_blocked_ms(tmp_path / "m.ms", rows_per_field=24, nchan=32)
    marker = np.full((72, 32, 4), -3.5 + 2.25j, np.complex64)
    with wb.WriteBack(ms, stage="seed") as w:
        w.ensure_column("MODEL_DATA", init=lambda s, n: marker[s : s + n])

    sources = [
        sky.Source(name="A", ra=5.1462, dec=-1.11199, i=8.0, freq0=1.3e9, spi=(-0.5,))
    ]
    lsm = tmp_path / "sky.txt"
    lsm.write_text(sky.dumps_wsclean(sources), encoding="utf-8")

    reads, writes = [], []

    def on_chunk(kind, name, start, n):
        if kind == "written" and name == "MODEL_DATA":
            writes.append((start, n))

    # Field 0 occupies rows 0..23: chunk (0, 16) is wholly selected (no read!),
    # chunk (16, 16) is partially selected (rows 16..23 selected, 24..31 kept -> 1 read!),
    # chunks (32, 16), (48, 16), (64, 8) are unselected (no read, no write!).
    with wb.WriteBack(ms, stage="setjy", on_chunk=on_chunk) as w:
        real_read = w.read

        def watched_read(name, start, n, chans=None):
            if name == "MODEL_DATA":
                reads.append((start, n))
            return real_read(name, start, n, chans=chans)

        w.read = watched_read
        receipt = calmodels.set_model(
            ms, "J1939-6342", {"skymodel": str(lsm)}, chunk_rows=16, session=w
        )

    assert receipt["column_added"] is False
    assert reads == [(16, 16)]
    assert writes == [(0, 16), (16, 16)]
    out = read(ms, "MODEL_DATA")
    assert out[24:].tobytes() == marker[24:].tobytes()


def test_interrupted_deferred_initialisation_recovers_and_non_unity_column_keeps_default(
    tmp_path,
):
    ms = _make_blocked_ms(tmp_path / "m.ms", rows_per_field=16, nchan=16)
    # Simulate a session that added MODEL_DATA with init="deferred" and failed before initialised().
    try:
        with wb.WriteBack(ms, stage="setjy") as w:
            assert w.ensure_column("MODEL_DATA", init="deferred") is True
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    assert wb.read_journal(ms)["initialising"] == ["MODEL_DATA"]

    with wb.WriteBack(ms, stage="setjy", on_interrupted="continue") as w:
        r = calmodels.set_model(
            ms, "J1939-6342", {"standard": "SR2016"}, chunk_rows=16, session=w
        )
    # Column already existed in the table, so column_added is False, yet unselected rows were unity-initialised.
    assert r["column_added"] is False
    assert wb.read_journal(ms)["initialising"] == []
    out = read(ms, "MODEL_DATA")
    rest = out[16:]
    assert np.all(rest[..., [0, 3]] == 1) and np.all(rest[..., [1, 2]] == 0)

    # Non-unity DEFAULT_INIT column ("CORRECTED_DATA" -> init="data") copies DATA to unselected rows.
    r2 = calmodels.set_model(
        ms,
        "3C286",
        calmodels.Manual(5.0, 1e9, ()),
        column="CORRECTED_DATA",
        chunk_rows=16,
    )
    assert r2["column_added"] is True
    corr_col = read(ms, "CORRECTED_DATA")
    with core_ms.open_table(ms) as t:
        data_col = t.getcol("DATA")
    assert corr_col[:16].tobytes() == data_col[:16].tobytes()
    assert corr_col[32:].tobytes() == data_col[32:].tobytes()
    assert np.all(corr_col[16:32][..., [0, 3]] == 5.0)
