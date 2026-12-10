# SPDX-License-Identifier: MIT
"""Issue #450: with one process, the CASA apply reads chunk i+1 and writes
chunk i-1 while chunk i is corrected on a worker thread
(`core_tasks.overlapped`, the pattern of #174's flag stage). Every column
and summary must equal the serial loop's bit for bit: on a new and on an
existing output column, with part of the rows selected, with rows a table
does not cover (their old values read on the MS's thread), with calwt and
with P."""

import shutil
import threading
from pathlib import Path

import numpy as np
import pytest
from rang import applycal, cal_chain, core_ms, core_ms_write, core_tasks
from rang import core_writeback as wb
from rang.formats import caltable
from test_c2e_calibrate import calibrator_ms, reference_terms

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)

COLUMNS = ("CORRECTED_DATA", "FLAG", "FLAG_ROW", "WEIGHT", "WEIGHT_SPECTRUM")


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    root = tmp_path_factory.mktemp("overlap450")
    ms = calibrator_ms(root / "x.ms", seed=450)
    work = shutil.copytree(ms, root / "work.ms")
    cal_chain.run(
        work, reference_terms()[:3], out_dir=root / "t", weight_column="WEIGHT"
    )
    return ms, [str(root / "t" / n) for n in ("K", "G", "B")]


def _other_spw(path):
    """The table at `path` with its solutions moved to spectral window 1:
    it covers no row."""
    table = caltable.read(path)
    table.main["SPECTRAL_WINDOW_ID"] = [1] * len(table.main["SPECTRAL_WINDOW_ID"])
    return table


def _columns(ms):
    with core_ms.open_table(ms) as t:
        have = t.colnames()
        return {k: t.getcol(k).tobytes() for k in COLUMNS if k in have}


def _old_column(ms):
    """An existing CORRECTED_DATA holding values unlike DATA's."""
    wb.add_imaging_columns(ms, columns=("CORRECTED_DATA",))
    with core_ms.open_table(ms) as t:
        shape = t.getcol("DATA").shape
    old = (np.arange(np.prod(shape)).reshape(shape) * (1 - 2j)).astype(np.complex64)
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("CORRECTED_DATA", old)


CASES = {
    "fresh-part": {"field": [0]},
    "fresh-all-calwt": {"field": [0, 1], "calwt": [False, True, True]},
    "existing-part": {"field": [0], "existing": True},
    # every row selected, a table of another spw: the old values are read
    # after the correction (`_keep_old`)
    "existing-all-uncovered": {"field": [0, 1], "existing": True, "uncovered": True},
    "existing-all-calwt": {"field": [0, 1], "existing": True, "calwt": [True]},
    "parang": {"field": [0, 1], "parang": True},
    "groups": {"groups": True},
    "groups-existing-parang": {"groups": True, "existing": True, "parang": True},
}


def _apply(ms, tables, case, overlap):
    case = dict(case)
    if case.pop("existing", False):
        _old_column(ms)
    if case.pop("parang", False):
        pytest.importorskip("astropy")
        from test_c6w_polwire import _with_feed

        _with_feed(ms)
        case["parang"] = True
    if case.pop("uncovered", False):
        tables = [*tables, _other_spw(tables[0])]
    ex = core_tasks.Executor(overlap=overlap)
    if case.pop("groups", False):
        groups = [
            {"gaintable": tables, "calwt": [False, True], "field": [0]},
            {"gaintable": tables[:1], "interp": ["nearest"], "field": [1]},
        ]
        out = applycal.applycal_groups(ms, groups, chunk_rows=7, executor=ex, **case)
    else:
        out = [applycal.applycal(ms, tables, chunk_rows=7, executor=ex, **case)]
    for s in out:
        s.pop("ms")
    return out, _columns(ms)


@pytest.mark.parametrize("name", list(CASES))
def test_the_overlapped_apply_writes_the_serial_bytes(
    made, tmp_path, monkeypatch, name
):
    src, tables = made
    calls, keeps = [], []
    overlapped, keep_old = core_tasks.overlapped, applycal._keep_old

    def spy_overlapped(*a, **k):
        calls.append(threading.get_ident())
        return overlapped(*a, **k)

    def spy_keep(source, part, column):
        keeps.append(part is not None and part.get("keep") is not None)
        return keep_old(source, part, column)

    monkeypatch.setattr(core_tasks, "overlapped", spy_overlapped)
    monkeypatch.setattr(applycal, "_keep_old", spy_keep)
    arms = {}
    for overlap in (False, True):
        calls.clear()
        ms = Path(shutil.copytree(src, tmp_path / f"o{overlap}" / "x.ms"))
        arms[overlap] = _apply(ms, tables, CASES[name], overlap)
        assert bool(calls) is overlap  # the overlapped loop ran, or did not
    assert arms[True][0] == arms[False][0]
    assert arms[True][1] == arms[False][1]
    if "uncovered" in CASES[name]:
        assert any(keeps)


def test_overlapped_reads_here_and_runs_kernels_on_one_other_thread():
    here = threading.get_ident()
    reads, kernels = [], []

    def read(i):
        reads.append(threading.get_ident())
        return i * 10

    def kernel(i, x):
        kernels.append(threading.get_ident())
        return (i, x + 1)

    assert list(core_tasks.overlapped(range(5), read, kernel)) == [
        (i, 10 * i + 1) for i in range(5)
    ]
    assert set(reads) == {here}
    assert len(set(kernels)) == 1 and here not in kernels
    assert list(core_tasks.overlapped([], read, kernel)) == []


@pytest.mark.parametrize("where", ["read", "kernel"])
def test_overlapped_raises_a_failure_in_its_turn(where):
    """The results before a failed read or kernel are delivered first, as in
    the serial loop, and nothing after it."""

    def read(i):
        if where == "read" and i == 3:
            raise OSError("read 3")
        return i

    def kernel(i, x):
        if where == "kernel" and i == 3:
            raise ValueError("kernel 3")
        return x

    got = []
    with pytest.raises((OSError, ValueError), match=f"{where} 3"):
        got.extend(core_tasks.overlapped(range(6), read, kernel))
    assert got == [0, 1, 2]


def test_the_angle_table_is_the_per_antenna_angle_bit_for_bit(made, tmp_path):
    """Issue #450: `angle_table_at` computes the antenna-independent part of
    the CASA-frame angle once per field; every angle keeps the bits of the
    per-antenna `parallactic_angle`."""
    pytest.importorskip("astropy")
    from rang import cal_pol
    from test_c6w_polwire import _with_feed

    ms = _with_feed(Path(shutil.copytree(made[0], tmp_path / "x.ms")))
    with core_ms.open_table(ms) as t:
        time, a1, a2 = (t.getcol(k) for k in ("TIME", "ANTENNA1", "ANTENNA2"))
    with core_ms.open_table(ms / "ANTENNA") as t:
        xyz = np.asarray(t.getcol("POSITION"), float)
    with core_ms.open_table(ms / "FIELD") as t:
        ra, dec = np.asarray(t.getcol("PHASE_DIR"), float)[1].reshape(-1)[:2]
    times = np.unique(time)
    used = np.union1d(a1, a2).astype(np.int64)
    recept = cal_pol.receptor_angles(ms)
    _, q = cal_pol.angle_table_at(ms, times, used, 1, "casa")
    for a in range(len(xyz)):
        want = (
            cal_pol.parallactic_angle(times, ra, dec, xyz[a], "casa") + recept[a]
            if a in used
            else np.zeros(len(times))
        )
        assert q[:, a].tobytes() == want.tobytes()
