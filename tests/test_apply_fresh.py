# SPDX-License-Identifier: MIT
"""Issue #85 (research/cal-io-fast.md): `applycal` on a new output column
writes DATA's values where it does not correct instead of pre-filling the
column, and reads an existing column only for rows that keep their value.
Every column must equal the pre-filled path bit for bit."""

import hashlib
import shutil

import numpy as np
import pytest
from rang import applycal, cal_chain, core_ms, core_ms_write, core_tasks
from rang import core_writeback as wb
from rang.formats import caltable
from test_c2e_calibrate import calibrator_ms, reference_terms

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)

COLUMNS = ("CORRECTED_DATA", "FLAG", "FLAG_ROW", "WEIGHT", "DATA")


def _sha(ms, name):
    with core_ms.open_table(ms) as t:
        return hashlib.sha256(
            np.ascontiguousarray(t.getcol(name)).tobytes()
        ).hexdigest()


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    root = tmp_path_factory.mktemp("fresh")
    ms = calibrator_ms(root / "x.ms", seed=85)
    work = shutil.copytree(ms, root / "work.ms")
    cal_chain.run(
        work, reference_terms()[:3], out_dir=root / "t", weight_column="WEIGHT"
    )
    return ms, [root / "t" / n for n in ("K", "G", "B")]


def _other_spw(path):
    """The table at `path` with its solutions moved to spectral window 1."""
    table = caltable.read(path)
    table.main["SPECTRAL_WINDOW_ID"] = [1] * len(table.main["SPECTRAL_WINDOW_ID"])
    return table


@pytest.mark.parametrize(
    "case",
    [
        {"field": [0]},  # chunks of TGT only: no selected row
        {"field": [0, 1], "uncovered": True},  # a table of another spw
        {"field": [0], "chunk_rows": 7},
        {"field": [0, 1], "calwt": [True], "chunk_rows": 13},
    ],
)
def test_fresh_column_equals_the_prefilled_one(made, tmp_path, case):
    src, tables = made
    case = dict(case)
    kw = {
        "interp": ["linear"],
        "gainfield": ["0"],
        "calwt": case.pop("calwt", [False]),
        **case,
    }
    if kw.pop("uncovered", False):
        tables = [*tables, _other_spw(tables[0])]
        kw["gainfield"] = ["0", "0", "0", ""]
    fresh = shutil.copytree(src, tmp_path / "fresh.ms")
    filled = shutil.copytree(src, tmp_path / "filled.ms")
    wb.add_imaging_columns(filled, columns=("CORRECTED_DATA",))
    a = applycal.applycal(fresh, tables, **kw)
    b = applycal.applycal(filled, tables, **kw)
    assert a["column_added"] and not b["column_added"]
    a.pop("ms"), b.pop("ms"), a.pop("column_added"), b.pop("column_added")
    assert a == b
    for name in COLUMNS:
        assert _sha(fresh, name) == _sha(filled, name), name
    assert wb.read_journal(fresh)["initialising"] == []


def test_an_existing_column_keeps_its_rows_outside_the_correction(made, tmp_path):
    src, tables = made
    ms = shutil.copytree(src, tmp_path / "x.ms")
    wb.add_imaging_columns(ms, columns=("CORRECTED_DATA",))
    with core_ms.open_table(ms) as t:
        shape = t.getcol("DATA").shape
        field = t.getcol("FIELD_ID")
    old = (np.arange(np.prod(shape)).reshape(shape) * (1 + 1j)).astype(np.complex64)
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("CORRECTED_DATA", old)
    # A table of another spectral window covers no row: every selected row
    # is uncovered and keeps `old`, also in chunks whose rows are all
    # selected; TGT is not selected and keeps it too.
    applycal.applycal(ms, [_other_spw(tables[0])], field=[0], chunk_rows=5)
    with core_ms.open_table(ms) as t:
        assert np.array_equal(t.getcol("CORRECTED_DATA"), old)
    # Corrected where covered, `old` elsewhere.
    applycal.applycal(ms, tables, gainfield=["0"], field=[0], chunk_rows=5)
    with core_ms.open_table(ms) as t:
        new = t.getcol("CORRECTED_DATA")
    assert np.array_equal(new[field == 1], old[field == 1])
    assert not np.array_equal(new[field == 0], old[field == 0])


def test_the_executor_writes_the_same_fresh_column(made, tmp_path):
    src, tables = made
    serial = shutil.copytree(src, tmp_path / "serial.ms")
    pooled = shutil.copytree(src, tmp_path / "pooled.ms")
    kw = {"gainfield": ["0"], "field": [0], "chunk_rows": 11}
    applycal.applycal(serial, tables, **kw)
    ex = core_tasks.Executor(processes=2, threads=1)
    try:
        applycal.applycal(pooled, tables, executor=ex, **kw)
    finally:
        ex.close()
    for name in COLUMNS:
        assert _sha(serial, name) == _sha(pooled, name), name
