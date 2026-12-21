# SPDX-License-Identifier: MIT
"""Issue #550: `RowSource.getcol_rows` selects `baseline_id` and `frequency` in
`isel` before `.values`, and `run_flag`/`_write_flags` write from contiguous
`(rows, flags)` arrays instead of a per-row Python `dict`, with byte-identical
outputs against the pre-#550 paths on the `m05` MSv4 fixture store."""

import copy
import hashlib
import zipfile
from pathlib import Path

import numpy as np
import pytest
from snel import msv4

pytestmark = pytest.mark.skipif(
    not msv4.has_msv4(), reason="the [msv4] extra is absent"
)

DATA = Path(__file__).resolve().parent / "data" / "msv4"
STRATEGY = (
    Path(__file__).resolve().parents[1]
    / "research"
    / "results"
    / "e2-acceptance-scripts"
    / "mk_rfi_flagging_calibrator_fields_firstpass.yaml"
)


def _extract_m05(root: Path) -> Path:
    with zipfile.ZipFile(DATA / "m05.zip") as zf:
        zf.extractall(root)
    return next(root.glob("*.ps.zarr"))


def _files(path: Path) -> dict[str, bytes]:
    return {
        p.relative_to(path).as_posix(): p.read_bytes()
        for p in sorted(Path(path).rglob("*"))
        if p.is_file()
    }


def _old_getcol_rows(src: msv4.RowSource, name: str, rows, chans=None):
    """Pre-#550 `RowSource.getcol_rows`: time-only `isel`, NumPy slice after."""
    part = src.partition
    rows = np.asarray(rows, np.int64)
    if name == "FLAG_ROW" and part.flag_row_variable is None:
        return np.zeros(len(rows), bool)
    if name == "FLAG_ROW":
        var = part.flag_row_variable
    elif name in msv4.COLUMN_GROUPS:
        var = part.variables["correlated_data"]
    elif name == "FLAG":
        var = part.variables["flag"]
    elif name == "WEIGHT_SPECTRUM":
        var = part._weight()
    elif name == "SIGMA_SPECTRUM":
        var = part._sigma()
    else:
        raise ValueError(name)
    ti, bi = src.ti[rows], src.bi[rows]
    t0, t1 = int(ti.min()), int(ti.max()) + 1
    block = np.asarray(part.ds[var].isel(time=slice(t0, t1)).values)
    if name == "FLAG":
        block = part._flag_as_bool(block)
    out = block[ti - t0, bi]
    if chans is not None and out.ndim > 1:
        out = out[:, chans]
    return np.ascontiguousarray(out)


def _old_write_flags_dict(zarr, store, part, ti, bi, new_dict):
    """Pre-#550 `_write_flags`: per-row Python `dict` `{row: (chan, corr)}`."""
    var = part.variables["flag"]
    record = {"flag_variable": var, "time_writes": 0}
    rows = np.asarray(sorted(new_dict), np.int64)
    if not len(rows):
        return record
    array = zarr.open_array(store=str(Path(store) / part.name / var), mode="r+")
    step = int(array.chunks[0]) or len(part.time)
    t_rows = ti[rows]
    for c0 in range(0, len(part.time), step):
        c1 = min(c0 + step, len(part.time))
        here = rows[(t_rows >= c0) & (t_rows < c1)]
        if not len(here):
            continue
        block = np.asarray(array[c0:c1])
        values = np.stack([new_dict[int(r)] for r in here])
        block[ti[here] - c0, bi[here]] = values.astype(block.dtype)
        array[c0:c1] = block
        record["time_writes"] += 1
    digest = hashlib.sha256()
    for r in rows:
        digest.update(np.ascontiguousarray(new_dict[int(r)]).tobytes())
    record["flag_dtype"] = str(array.dtype)
    record["flagged_cells"] = int(sum(int(new_dict[int(r)].sum()) for r in rows))
    record["flag_sha256"] = digest.hexdigest()
    return record


def _enrich_partition_for_all_columns(store: Path, part_name: str, uint8_flag: bool):
    import zarr

    rng = np.random.default_rng(550)
    ps = msv4.open_processing_set(store)
    part = ps.partition(part_name)
    shape = (
        len(part.time),
        part.nbaseline,
        len(part.frequency),
        len(part.polarization),
    )
    sigma = (rng.uniform(0.5, 2.0, size=shape)).astype(np.float32)
    s_arr = zarr.create_array(
        store=str(store / part_name / "SIGMA_SPECTRUM"),
        shape=shape,
        chunks=(max(1, shape[0] // 2), max(1, shape[1] // 2), shape[2], shape[3]),
        dtype="float32",
        dimension_names=list(msv4.GRID),
        overwrite=True,
    )
    s_arr[:] = sigma
    frow = rng.integers(0, 2, size=shape[:2], dtype=np.uint8).astype(bool)
    fr_arr = zarr.create_array(
        store=str(store / part_name / msv4.FLAG_ROW_VARIABLE),
        shape=shape[:2],
        chunks=(max(1, shape[0] // 2), max(1, shape[1] // 2)),
        dtype="bool",
        dimension_names=["time", "baseline_id"],
        overwrite=True,
    )
    fr_arr[:] = frow
    if uint8_flag:
        fvar = part.variables["flag"]
        old_flag = np.asarray(
            zarr.open_array(store=str(store / part_name / fvar), mode="r")[:]
        ).astype(np.uint8)
        u_arr = zarr.create_array(
            store=str(store / part_name / fvar),
            shape=old_flag.shape,
            chunks=(max(1, shape[0] // 2), max(1, shape[1] // 2), shape[2], shape[3]),
            dtype="uint8",
            dimension_names=list(msv4.GRID),
            overwrite=True,
        )
        u_arr[:] = old_flag
    zarr.consolidate_metadata(str(store))


def test_row_source_isel_selects_baseline_and_frequency_byte_identical(
    tmp_path, monkeypatch
):
    import xarray as xr

    store = _extract_m05(tmp_path)
    ps0 = msv4.open_processing_set(store)
    pnames = list(ps0.names)
    _enrich_partition_for_all_columns(store, pnames[0], uint8_flag=True)

    ps = msv4.open_processing_set(store)
    for idx, pname in enumerate(pnames):
        part = ps.partition(pname)
        src = msv4.RowSource(part)
        nrows = len(src.ti)
        nchan = len(part.frequency)
        # Single baseline, contiguous baseline block, sparse baselines,
        # reversed/unsorted/duplicate rows, and full partition.
        b_zero = np.flatnonzero(src.bi == 0)
        b_pair = np.flatnonzero(np.isin(src.bi, [0, part.nbaseline - 1]))
        b_contig = np.flatnonzero(
            (src.bi >= 1) & (src.bi <= min(2, part.nbaseline - 1))
        )
        row_sets = [
            b_zero,
            b_contig if len(b_contig) else np.arange(nrows),
            b_pair,
            np.arange(nrows)[::-1],
            np.array([nrows - 1, 0, nrows // 2, 0], dtype=np.int64),
            np.arange(nrows),
        ]
        chan_sets = [
            None,
            slice(1, min(3, nchan)),
            slice(0, nchan, 2),
            slice(nchan - 1, None, -1),
            min(1, nchan - 1),
            -1,
            np.array([nchan - 1, 0, min(1, nchan - 1)], dtype=np.int64),
            np.arange(nchan) % 2 == 0,
        ]
        cols = ["DATA", "FLAG", "WEIGHT_SPECTRUM", "FLAG_ROW"]
        if idx == 0:
            cols.append("SIGMA_SPECTRUM")
        for col in cols:
            for rsel in row_sets:
                for csel in chan_sets:
                    got = src.getcol_rows(col, rsel, chans=csel)
                    want = _old_getcol_rows(src, col, rsel, chans=csel)
                    assert got.dtype == want.dtype
                    assert got.shape == want.shape
                    assert got.flags["C_CONTIGUOUS"]
                    assert got.tobytes() == want.tobytes()

    # Spy on DataArray.isel to verify baseline_id and frequency are selected
    # before `.values` materializes the Zarr block.
    part = ps.partition(pnames[0])
    src = msv4.RowSource(part)
    seen = []
    orig_isel = xr.DataArray.isel

    def spy_isel(self, indexers=None, drop=False, missing_dims="raise", **kwargs):
        merged = dict(indexers or {}, **kwargs)
        out = orig_isel(
            self, indexers=indexers, drop=drop, missing_dims=missing_dims, **kwargs
        )
        seen.append((merged, out.shape))
        return out

    monkeypatch.setattr(xr.DataArray, "isel", spy_isel)
    one_bl = np.flatnonzero(src.bi == min(1, part.nbaseline - 1))
    got = src.getcol_rows("DATA", one_bl, chans=slice(1, 3))
    assert seen, "DataArray.isel was not called"
    indexers, sliced_shape = seen[-1]
    assert "baseline_id" in indexers
    assert "frequency" in indexers
    assert sliced_shape[1] == 1
    assert sliced_shape[2] == min(2, len(part.frequency) - 1)
    assert got.shape[0] == len(one_bl)

    seen.clear()
    sparse_bl = np.flatnonzero(np.isin(src.bi, [0, part.nbaseline - 1]))
    if part.nbaseline > 2:
        src.getcol_rows("DATA", sparse_bl, chans=slice(0, 2))
        _, sparse_shape = seen[-1]
        assert sparse_shape[1] == 2


def test_store_source_matches_old_getcol_rows_on_m05(tmp_path):
    store = _extract_m05(tmp_path)
    ss = msv4.StoreSource(store)
    rng = np.random.default_rng(5501)
    # Cross-partition queries with a uniform channel selection (`m05`'s two
    # partitions have 4 and 8 channels respectively) and per-partition queries
    # with `chans=None`.
    cross_query = rng.integers(0, ss.nrows, size=17, dtype=np.int64)
    part0_query = rng.integers(0, int(ss.offsets[1]), size=9, dtype=np.int64)
    cases = [
        (part0_query, None),
        (cross_query, slice(1, 3)),
        (cross_query, np.array([3, 0], dtype=np.int64)),
    ]
    for col in ("DATA", "FLAG", "WEIGHT_SPECTRUM", "FLAG_ROW"):
        for query, chans in cases:
            got = ss.getcol_rows(col, query, chans=chans)
            which = np.searchsorted(ss.offsets, query, side="right") - 1
            want = None
            for k in np.unique(which):
                sel = np.flatnonzero(which == k)
                sub = _old_getcol_rows(
                    ss.source(int(k), msv4.COLUMN_GROUPS.get(col, "base")),
                    col,
                    query[sel] - ss.offsets[k],
                    chans=chans,
                )
                if want is None:
                    want = np.empty((len(query), *sub.shape[1:]), sub.dtype)
                want[sel] = sub
            assert got.dtype == want.dtype
            assert got.shape == want.shape
            assert got.tobytes() == want.tobytes()


def _strip_timings(summary: dict) -> dict:
    cleaned = copy.deepcopy(summary)
    cleaned.pop("seconds", None)
    cleaned.pop("store", None)
    for part in cleaned.get("partitions", []):
        for grp in part.get("groups", []):
            grp.pop("core_seconds", None)
    return cleaned


@pytest.mark.parametrize("uint8_flag", [False, True])
def test_run_flag_and_write_flags_byte_identical_to_old_dict_path(
    tmp_path, monkeypatch, uint8_flag
):
    store_new = _extract_m05(tmp_path / "new")
    store_old = _extract_m05(tmp_path / "old")
    if uint8_flag:
        first = next(iter(msv4.open_processing_set(store_new).names))
        _enrich_partition_for_all_columns(store_new, first, uint8_flag=True)
        _enrich_partition_for_all_columns(store_old, first, uint8_flag=True)
    assert _files(store_new) == _files(store_old)

    cfg = tmp_path / "flag.yaml"
    cfg.write_text(
        f"version: 1\nflag: {{strategy: {STRATEGY.as_posix()}}}\n",
        encoding="utf-8",
    )

    # max_rows=2 forces multi-block baseline chunking through RowSource.getcol_rows
    # and multi-chunk reassembly into _write_flags.
    summary_new = msv4.flag(store_new, cfg, max_rows=2)

    real_write = msv4._write_flags

    def old_path_bridge(zarr_mod, st, part, ti, bi, payload):
        if isinstance(payload, dict):
            as_dict = payload
        else:
            r_arr, f_arr = payload
            # Shuffle order before inserting into dict to exercise old dict+sorted path
            perm = np.arange(len(r_arr))[::-1]
            as_dict = {int(r_arr[i]): f_arr[i] for i in perm}
        return _old_write_flags_dict(zarr_mod, st, part, ti, bi, as_dict)

    monkeypatch.setattr(msv4, "_write_flags", old_path_bridge)
    monkeypatch.setattr(
        msv4.RowSource,
        "getcol_rows",
        lambda self, name, rows, chans=None: _old_getcol_rows(
            self, name, rows, chans=chans
        ),
    )
    summary_old = msv4.flag(store_old, cfg, max_rows=2)
    monkeypatch.setattr(msv4, "_write_flags", real_write)

    assert _strip_timings(summary_new) == _strip_timings(summary_old)
    assert _files(store_new) == _files(store_old)


def test_write_flags_accepts_unsorted_tuple_and_legacy_dict_identically(tmp_path):
    import zarr

    store_a = _extract_m05(tmp_path / "a")
    store_b = _extract_m05(tmp_path / "b")
    store_c = _extract_m05(tmp_path / "c")
    pname = next(iter(msv4.open_processing_set(store_a).names))
    part_a = msv4.open_processing_set(store_a).partition(pname)
    part_b = msv4.open_processing_set(store_b).partition(pname)
    part_c = msv4.open_processing_set(store_c).partition(pname)
    ti, bi = part_a.cells()
    rng = np.random.default_rng(5502)
    chosen = np.array([len(ti) - 1, 0, len(ti) // 2], dtype=np.int64)
    flags = rng.integers(
        0, 2, size=(len(chosen), len(part_a.frequency), len(part_a.polarization))
    ).astype(bool)
    as_dict = {int(r): f for r, f in zip(chosen, flags)}

    rec_tuple = msv4._write_flags(zarr, store_a, part_a, ti, bi, (chosen, flags))
    rec_dict = msv4._write_flags(zarr, store_b, part_b, ti, bi, as_dict)
    rec_old = _old_write_flags_dict(zarr, store_c, part_c, ti, bi, as_dict)

    assert rec_tuple == rec_dict == rec_old
    assert _files(store_a) == _files(store_b) == _files(store_c)
