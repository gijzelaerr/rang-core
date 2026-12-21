# SPDX-License-Identifier: MIT
"""Issue #270 (and #57's 2^31 question): the core table reader and writer on
tables past 2^31 cells and tile files past 4 GiB, up to the size of a 10.6 h
full-resolution MeerKAT track (4.1e10 cells, a 328 GB DATA tile file).

The tiled tables are sparse: the writer sizes tile files with `set_len`, so
only the tiles written take disk, and these run where the file system makes
sparse files (Linux and macOS; skipped on Windows, where NTFS fills the gap).
Each case writes three-row blocks at the first, the middle and the last
rows, reads them back with snelkat's reader and, when casacure (the optional
casacore oracle) is installed, with casacore. The other direction is a table
casacure creates, which snelkat reads and writes at the high rows. A
StandardStMan indirect array file past 4 GiB is not sparse (4.4 GB written),
so that case runs only on a disk with 30 GB free."""

import shutil
import subprocess
import sys

import numpy as np
import pytest
from snel import core, core_ms, core_ms_write

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
NCHAN, NCORR = 1024, 4
JUST_PAST_2_31 = 524_296  # rows: 2,147,516,416 cells, a 17 GB DATA tile file
TRACK = 10_000_000  # rows: 4.1e10 cells, a 328 GB DATA tile file
MANAGERS = ("TiledShapeStMan", "TiledColumnStMan")


@pytest.fixture(scope="module")
def sparse(tmp_path_factory):
    """Skip unless a file sized with truncate takes no disk here."""
    if sys.platform == "win32":
        pytest.skip("NTFS fills a file's gap on write; the tile files are not sparse")
    probe = tmp_path_factory.mktemp("sparse") / "probe"
    with open(probe, "wb") as f:
        f.truncate(1 << 32)
    blocks = getattr(probe.stat(), "st_blocks", None)
    probe.unlink()
    if blocks is None or blocks * 512 > 1 << 20:
        pytest.skip("the temporary directory's file system makes no sparse files")


def _ct():
    try:
        import casacure.tables as ct
    except ImportError:
        return None
    return ct


def _values(nrow, seed):
    rng = np.random.default_rng(seed)
    shape = (3, NCHAN, NCORR)
    return {
        r: (
            (rng.standard_normal(shape) + 1j * rng.standard_normal(shape)).astype(
                np.complex64
            ),
            rng.random(shape) < 0.5,
        )
        for r in (0, nrow // 2, nrow - 3)
    }


def _descs(manager):
    cols = [
        core_ms_write.makearrcoldesc(
            "DATA", 0j, shape=[NCHAN, NCORR], valuetype="complex",
            datamanagertype=manager, datamanagergroup="TiledData",
        ),
        core_ms_write.makearrcoldesc(
            "FLAG", False, shape=[NCHAN, NCORR], valuetype="boolean",
            datamanagertype=manager, datamanagergroup="TiledFlag",
        ),
    ]  # fmt: skip
    dminfo = {
        "*1": {"TYPE": manager, "NAME": "TiledData", "COLUMNS": ["DATA"],
               "SPEC": {"DEFAULTTILESHAPE": [NCORR, NCHAN, 8]}},
        "*2": {"TYPE": manager, "NAME": "TiledFlag", "COLUMNS": ["FLAG"],
               "SPEC": {"DEFAULTTILESHAPE": [NCORR, NCHAN, 64]}},
    }  # fmt: skip
    return [core_ms_write._column_args(c) for c in core_ms_write.maketabdesc(cols)], (
        core_ms_write._manager_args(dminfo)
    )


def _create(path, nrow, manager):
    descs, managers = _descs(manager)
    writer = core.extension().ms_create_table(
        str(path), ("big", "", ""), descs, managers, ("", "", ""), nrow, False, False
    )
    return core_ms_write.Table(path, _writer=writer)


def _check_snel(path, vals, nrow):
    with core_ms.open_table(path) as t:
        assert t.nrows == nrow
        for r, (d, f) in vals.items():
            assert np.array_equal(t.getcol("DATA", r, 3), d), r
            assert np.array_equal(t.getcol("FLAG", r, 3), f), r
            # A channel slice and a row gather at the same offsets.
            assert np.array_equal(
                t.getcol("DATA", r, 3, chans=slice(1000, 1024)), d[:, 1000:]
            ), r
            rows = np.array([r + 2, r], np.int64)
            assert np.array_equal(t.getcol_rows("DATA", rows), d[[2, 0]]), r


def _check_casacore(path, vals, nrow):
    """casacure reads `path` in a fresh process (its table cache in this
    process may hold an older description of it)."""
    ct = _ct()
    if ct is None:
        return
    rows = sorted(vals)
    out = path.parent / f"{path.name}.casacore.npz"
    code = (
        "import sys, numpy as np, casacure.tables as ct\n"
        "t = ct.table(sys.argv[1], ack=False)\n"
        "rows = [int(r) for r in sys.argv[3:]]\n"
        "np.savez(sys.argv[2], nrow=t.nrows(),\n"
        "  data=np.stack([t.getcol('DATA', r, 3) for r in rows]),\n"
        "  flag=np.stack([t.getcol('FLAG', r, 3) for r in rows]))\n"
    )
    subprocess.run(
        [sys.executable, "-c", code, str(path), str(out), *map(str, rows)], check=True
    )
    got = np.load(out)
    assert int(got["nrow"]) == nrow
    for i, r in enumerate(rows):
        d, f = vals[r]
        assert np.array_equal(got["data"][i], d), r
        assert np.array_equal(got["flag"][i], f), r
    out.unlink()


@pytest.mark.parametrize("manager", MANAGERS)
@pytest.mark.parametrize("nrow", [JUST_PAST_2_31, TRACK])
def test_snel_writes_past_2_31_cells(sparse, tmp_path, manager, nrow):
    path = tmp_path / "big.tab"
    vals = _values(nrow, 270)
    with _create(path, nrow, manager) as t:
        for r, (d, f) in vals.items():
            t.putcol("DATA", d, r)
            t.putcol("FLAG", f, r)
        t.flush()
    data = next(p for p in path.iterdir() if p.name.startswith("table.f0_TSM"))
    assert data.stat().st_size >= nrow * NCHAN * NCORR * 8 > 1 << 34
    _check_snel(path, vals, nrow)
    _check_casacore(path, vals, nrow)
    shutil.rmtree(path)


def test_snel_grows_a_table_past_2_31_cells(sparse, tmp_path):
    """addrows in chunks (the growth path of split and ingest), then writes
    at the high rows."""
    path = tmp_path / "grown.tab"
    nrow = JUST_PAST_2_31
    vals = _values(nrow, 271)
    with _create(path, 1, "TiledShapeStMan") as t:
        left = nrow - 1
        while left:
            n = min(left, 1 << 17)
            t.addrows(n)
            left -= n
        for r, (d, f) in vals.items():
            t.putcol("DATA", d, r)
            t.putcol("FLAG", f, r)
        t.flush()
    _check_snel(path, vals, nrow)
    _check_casacore(path, vals, nrow)


@pytest.mark.parametrize("manager", MANAGERS)
def test_casacore_table_past_2_31_cells_read_and_written_by_snel(
    sparse, tmp_path, manager
):
    if _ct() is None:
        pytest.skip("casacure (the casacore oracle) is not installed")
    path = tmp_path / "cc.tab"
    nrow = TRACK
    vals = _values(nrow, 272)
    code = (
        "import sys, numpy as np, casacure.tables as ct\n"
        "m = sys.argv[3]\n"
        "d = ct.maketabdesc([\n"
        "  ct.makearrcoldesc('DATA', 0j, shape=[1024, 4], valuetype='complex',\n"
        "    datamanagertype=m, datamanagergroup='TiledData'),\n"
        "  ct.makearrcoldesc('FLAG', False, shape=[1024, 4], valuetype='boolean',\n"
        "    datamanagertype=m, datamanagergroup='TiledFlag')])\n"
        "dm = {'*1': {'TYPE': m, 'NAME': 'TiledData', 'COLUMNS': ['DATA'],\n"
        "             'SPEC': {'DEFAULTTILESHAPE': np.array([4, 1024, 8])}},\n"
        "      '*2': {'TYPE': m, 'NAME': 'TiledFlag', 'COLUMNS': ['FLAG'],\n"
        "             'SPEC': {'DEFAULTTILESHAPE': np.array([4, 1024, 64])}}}\n"
        "v = np.load(sys.argv[4])\n"
        "t = ct.table(sys.argv[1], d, nrow=int(sys.argv[2]), dminfo=dm, ack=False)\n"
        "for i, r in enumerate(v['rows']):\n"
        "    t.putcol('DATA', v['data'][i], int(r), 3)\n"
        "    t.putcol('FLAG', v['flag'][i], int(r), 3)\n"
        "t.close()\n"
    )
    rows = sorted(vals)
    given = tmp_path / "vals.npz"
    np.savez(
        given,
        rows=np.array(rows),
        data=np.stack([vals[r][0] for r in rows]),
        flag=np.stack([vals[r][1] for r in rows]),
    )
    subprocess.run(
        [sys.executable, "-c", code, str(path), str(nrow), manager, str(given)],
        check=True,
    )
    _check_snel(path, vals, nrow)
    # snelkat writes into casacore's table at the high rows; casacore reads it.
    new = {r: (d * 2, ~f) for r, (d, f) in vals.items()}
    t = core_ms_write.open_table(path, readonly=False)
    try:
        for r, (d, f) in new.items():
            t.putcol("DATA", d, r)
            t.putcol("FLAG", f, r)
        t.flush()
    finally:
        t.close()
    _check_snel(path, new, nrow)
    _check_casacore(path, new, nrow)


def test_snel_adds_a_column_to_a_table_past_2_31_cells(sparse, tmp_path):
    """addcols (write-back's ensure_column) on a table of TRACK rows."""
    path = tmp_path / "add.tab"
    nrow = TRACK
    desc = core_ms_write.makescacoldesc("TIME", 0.0)
    args = [core_ms_write._column_args(c) for c in core_ms_write.maketabdesc([desc])]
    core.extension().ms_create_table(
        str(path), ("big", "", ""), args, core_ms_write._manager_args({}),
        ("", "", ""), nrow, False, False,
    ).close()  # fmt: skip
    vals = _values(nrow, 273)
    t = core_ms_write.open_table(path, readonly=False)
    try:
        for name, value, kind, group in (
            ("DATA", 0j, "complex", "TiledData"),
            ("FLAG", False, "boolean", "TiledFlag"),
        ):
            t.addcols(
                core_ms_write.makearrcoldesc(
                    name, value, shape=[NCHAN, NCORR], valuetype=kind,
                    datamanagertype="TiledShapeStMan", datamanagergroup=group,
                ),
                {"TYPE": "TiledShapeStMan", "NAME": group,
                 "SPEC": {"DEFAULTTILESHAPE": [NCORR, NCHAN, 8]}},
            )  # fmt: skip
        for r, (d, f) in vals.items():
            t.putcol("DATA", d, r)
            t.putcol("FLAG", f, r)
        t.flush()
    finally:
        t.close()
    _check_snel(path, vals, nrow)
    _check_casacore(path, vals, nrow)


def test_standard_manager_array_file_past_4_gib(tmp_path):
    """WEIGHT_SPECTRUM-shaped float cells in a StandardStMan (indirect array
    file, not sparse): 270,000 rows write a 4.4 GB file."""
    if shutil.disk_usage(tmp_path).free < 30e9:
        pytest.skip("needs 30 GB free (the indirect array file is not sparse)")
    path = tmp_path / "ssm.tab"
    nrow = 270_000
    rng = np.random.default_rng(274)
    vals = {
        r: rng.random((3, NCHAN, NCORR)).astype(np.float32)
        for r in (0, nrow // 2, nrow - 3)
    }
    desc = core_ms_write.makearrcoldesc(
        "WEIGHT_SPECTRUM", 0.0, shape=[NCHAN, NCORR], valuetype="float"
    )
    args = [core_ms_write._column_args(c) for c in core_ms_write.maketabdesc([desc])]
    writer = core.extension().ms_create_table(
        str(path), ("big", "", ""), args, core_ms_write._manager_args({}),
        ("", "", ""), nrow, False, False,
    )  # fmt: skip
    with core_ms_write.Table(path, _writer=writer) as t:
        for r, d in vals.items():
            t.putcol("WEIGHT_SPECTRUM", d, r)
        t.flush()
    assert (path / "table.f0i").stat().st_size > 1 << 32
    with core_ms.open_table(path) as t:
        for r, d in vals.items():
            assert np.array_equal(t.getcol("WEIGHT_SPECTRUM", r, 3), d), r
    if _ct() is not None:
        out = tmp_path / "ssm.npy"
        code = (
            "import sys, numpy as np, casacure.tables as ct\n"
            "t = ct.table(sys.argv[1], ack=False)\n"
            "np.save(sys.argv[2], np.stack([t.getcol('WEIGHT_SPECTRUM', int(r), 3)"
            " for r in sys.argv[3:]]))\n"
        )
        subprocess.run(
            [sys.executable, "-c", code, str(path), str(out), *map(str, sorted(vals))],
            check=True,
        )
        got = np.load(out)
        for i, r in enumerate(sorted(vals)):
            assert np.array_equal(got[i], vals[r]), r
