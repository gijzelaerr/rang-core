# SPDX-License-Identifier: MIT
"""Byte-identical tests for batched Ssm/Ism `read_rows` and `split` block I/O."""

import shutil
import subprocess
import sys

import numpy as np
import pytest
from snel import core_ms, split
from snel import core_ms_write as w


def _ssm_dminfo(columns, **spec):
    return {"TYPE": "StandardStMan", "NAME": "SSM", "SPEC": spec, "COLUMNS": columns}


def _ism_dminfo(columns, **spec):
    return {"TYPE": "IncrementalStMan", "NAME": "ISM", "SPEC": spec, "COLUMNS": columns}


def _assert_col_exact(got, want, label=""):
    got = np.asarray(got)
    want = np.asarray(want)
    assert got.shape == want.shape, label
    if want.dtype == object:
        assert got.tolist() == want.tolist(), label
    else:
        assert got.dtype == want.dtype, label
        assert got.tobytes() == want.tobytes(), label


@pytest.mark.parametrize("endian", ["little", "big"])
def test_ssm_getcol_rows_arbitrary_order_and_slices(tmp_path, endian):
    path = tmp_path / f"ssm-{endian}"
    cols = [
        w.makescacoldesc("I", 0),
        w.makescacoldesc("D", 0.0),
        w.makescacoldesc("B", False),
        w.makescacoldesc("S4", "", maxlen=4),
        w.makescacoldesc("S", ""),
        w.makearrcoldesc("UVW", 0.0, shape=[3], options=1),
        w.makearrcoldesc("AB", False, shape=[2, 5], options=1),
        w.makearrcoldesc("AS", "", shape=[3], options=1),
        w.makearrcoldesc("V", 0.0, shape=[4, 3]),
        w.makearrcoldesc("VS", "", shape=[2, 2]),
    ]
    names = [c["name"] for c in cols]
    n = 160
    with w.create_table(
        path,
        cols,
        nrow=n,
        dminfo={"*1": _ssm_dminfo(names, BUCKETSIZE=512)},
        endian=endian,
    ) as t:
        rng = np.random.default_rng(701)
        t.putcol("I", np.arange(n, dtype=np.int32) * 3 - 17)
        t.putcol("D", rng.standard_normal(n))
        t.putcol("B", (np.arange(n) % 3) == 0)
        for r in range(n):
            t.putcell("S4", r, f"k{r % 99:02d}")
            # Mix inline (<= 8 bytes) and string-bucket (> 8 bytes) strings.
            t.putcell("S", r, f"s{r}" if r % 2 == 0 else f"long-string-row-{r:04d}")
            t.putcell("AS", r, np.array([f"a{r}", "", f"long-item-{r:04d}"]))
            t.putcell("VS", r, np.array([[f"u{r}", f"v{r}"], ["", f"long-{r:04d}"]]))
        t.putcol("UVW", rng.standard_normal((n, 3)))
        t.putcol("AB", rng.random((n, 2, 5)) < 0.4)
        t.putcol("V", rng.standard_normal((n, 4, 3)))

    patterns = [
        np.array([], dtype=np.int64),
        np.array([0, n - 1, 1, n - 2, 77, 78, 79, 12, 12, 0], dtype=np.int64),
        # Baseline-major interleaved pattern typical of `split` with timebin > 0.
        np.concatenate([np.arange(b, n, 16, dtype=np.int64) for b in range(16)]),
        np.arange(n - 1, -1, -1, dtype=np.int64),
    ]
    with core_ms.open_table(path) as t:
        full = {name: t.getcol(name) for name in names}
        for k, rows in enumerate(patterns):
            for name in names:
                got = t.getcol_rows(name, rows)
                want = full[name][rows]
                _assert_col_exact(got, want, f"{endian}:{name}:pattern={k}")
            if len(rows):
                for name in ("V", "AB", "VS"):
                    got_s = t.getcol_rows(name, rows, chans=slice(0, 2))
                    want_s = full[name][rows][:, 0:2]
                    _assert_col_exact(got_s, want_s, f"{endian}:{name}:slice:{k}")


@pytest.mark.parametrize("endian", ["little", "big"])
def test_ism_getcol_rows_arbitrary_order_and_slices(tmp_path, endian):
    path = tmp_path / f"ism-{endian}"
    cols = [
        w.makescacoldesc("I", 0),
        w.makescacoldesc("S", ""),
        w.makescacoldesc("B", False),
        w.makearrcoldesc("A", 0.0, shape=[3], options=1),
        w.makearrcoldesc("AB", False, shape=[2, 5], options=1),
        w.makearrcoldesc("AS", "", shape=[3], options=1),
        w.makearrcoldesc("V", 0.0, shape=[4, 2]),
        w.makearrcoldesc("VS", "", shape=[2, 2]),
        w.makearrcoldesc("F", 0j, shape=[3], valuetype="complex"),
    ]
    names = [c["name"] for c in cols]
    n = 150
    with w.create_table(
        path,
        cols,
        nrow=n,
        dminfo={"*1": _ism_dminfo(names, BUCKETSIZE=512)},
        endian=endian,
    ) as t:
        # Row 0 must initialize indirect arrays so every row 0..n-1 is defined.
        for r in range(0, n, 3):
            t.putcell("I", r, r // 6)
            t.putcell("S", r, f"scan-{r // 9}" + "z" * (r % 7))
            t.putcell("B", r, bool((r // 3) % 2))
            t.putcell("A", r, np.arange(3.0) + r)
            t.putcell("AB", r, ((np.arange(10).reshape(2, 5) + r) % 3) == 0)
            t.putcell("AS", r, np.array([f"x{r}", "", f"long-{r:03d}"]))
            t.putcell("V", r, (np.arange(8.0).reshape(4, 2) + r * 0.5))
            t.putcell("VS", r, np.array([[f"p{r}", ""], [f"q{r}", f"r{r:03d}"]]))
            t.putcell("F", r, np.array([r + 1j, -0.5j * r, 2.0 + 0j], np.complex64))

    patterns = [
        np.array([], dtype=np.int64),
        np.array([2, 0, 1, 149, 73, 74, 75, 76, 12, 12, 88], dtype=np.int64),
        np.concatenate([np.arange(b, n, 15, dtype=np.int64) for b in range(15)]),
        np.arange(n - 1, -1, -1, dtype=np.int64),
    ]
    with core_ms.open_table(path) as t:
        full = {name: t.getcol(name) for name in names}
        for k, rows in enumerate(patterns):
            for name in names:
                got = t.getcol_rows(name, rows)
                want = full[name][rows]
                _assert_col_exact(got, want, f"{endian}:{name}:pattern={k}")
            if len(rows):
                for name in ("V", "AB", "VS"):
                    got_s = t.getcol_rows(name, rows, chans=slice(1, 2))
                    want_s = full[name][rows][:, 1:2]
                    _assert_col_exact(got_s, want_s, f"{endian}:{name}:slice:{k}")


@pytest.fixture(scope="module")
def split_ms_pair(tmp_path_factory):
    """`(ms_with_ws, ms_no_ws)` pair with flags and non-uniform weights."""
    out = tmp_path_factory.mktemp("split_io")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "snel.simtruth_ms",
            "generate",
            "small",
            str(out),
            "--workers",
            "1",
        ],
        check=True,
        capture_output=True,
        timeout=600,
    )
    ms_ws = out / "a1-small.ms"
    rng = np.random.default_rng(20261216)
    with w.open_table(str(ms_ws), readonly=False) as t:
        flag = t.getcol("FLAG")
        flag |= rng.random(flag.shape) < 0.25
        flag[:6, :8] = True
        t.putcol("FLAG", flag)
        ws = (t.getcol("WEIGHT_SPECTRUM") * rng.uniform(0.25, 3.0, flag.shape)).astype(
            np.float32
        )
        ws[6:10] = 0.0
        t.putcol("WEIGHT_SPECTRUM", ws)
        wt = (
            t.getcol("WEIGHT") * rng.uniform(0.5, 2.5, (flag.shape[0], flag.shape[2]))
        ).astype(np.float32)
        t.putcol("WEIGHT", wt)

    # Build a twin MS without WEIGHT_SPECTRUM to exercise the 2-D WEIGHT broadcast path.
    ms_nows = out / "a1-small-nows.ms"
    with core_ms.open_table(str(ms_ws)) as src:
        nrows = src.nrows
        _, nchan, ncorr = src.getcol("FLAG", 0, 1).shape
        desc, dminfo = split._main_desc(nchan, ncorr, with_ws=False)
        dst = w.default_ms(str(ms_nows), desc, dminfo)
        try:
            dst.addrows(nrows)
            for col in (
                *split.INT_COLUMNS,
                "TIME",
                "TIME_CENTROID",
                "INTERVAL",
                "EXPOSURE",
                "UVW",
                "FLAG_ROW",
                "DATA",
                "FLAG",
                "WEIGHT",
                "SIGMA",
            ):
                dst.putcol(col, src.getcol(col))
        finally:
            dst.close()
    for sub in (
        "ANTENNA",
        "DATA_DESCRIPTION",
        "FEED",
        "FIELD",
        "OBSERVATION",
        "POLARIZATION",
        "PROCESSOR",
        "SPECTRAL_WINDOW",
        "STATE",
    ):
        if (ms_ws / sub).is_dir():
            shutil.rmtree(ms_nows / sub, ignore_errors=True)
            shutil.copytree(ms_ws / sub, ms_nows / sub)
    return ms_ws, ms_nows


def test_block_reader_all_dispatch_branches(split_ms_pair):
    ms_ws, _ = split_ms_pair
    cases = [
        np.array([], dtype=np.int64),
        np.array([17], dtype=np.int64),
        np.arange(20, 45, dtype=np.int64),  # contiguous ascending
        np.array([3, 9, 10, 11, 42, 105], dtype=np.int64),  # ascending with gaps
        np.array(
            [23, 20, 24, 21, 22], dtype=np.int64
        ),  # permutation of contiguous slab
        np.array([105, 9, 42, 3, 11, 10], dtype=np.int64),  # permutation with gaps
        np.array([10, 3, 10, 42, 3], dtype=np.int64),  # duplicates fallback
    ]
    check_cols = (
        "DATA",
        "FLAG",
        "WEIGHT_SPECTRUM",
        "WEIGHT",
        "UVW",
        "TIME",
        "ANTENNA1",
        "SCAN_NUMBER",
    )
    with core_ms.open_table(str(ms_ws)) as t:
        full = {c: t.getcol(c) for c in check_cols}
        for k, rows in enumerate(cases):
            read_col = split._block_reader(t, rows)
            for c in check_cols:
                _assert_col_exact(read_col(c), full[c][rows], f"case={k}:{c}")


def _reference_split(ms, out, *, field=None, scan=None, chanbin=1, timebin=0.0):
    """Reference split reading every column via `t.getcol(c)[rows]` in memory."""
    p = split.plan(ms, field, scan, timebin)
    rows, starts = p["rows"], p["starts"]
    with core_ms.open_table(str(ms)) as t:
        has_ws = "WEIGHT_SPECTRUM" in t.columns
        full = {
            c: t.getcol(c)
            for c in (
                *split.INT_COLUMNS,
                "TIME",
                "TIME_CENTROID",
                "INTERVAL",
                "EXPOSURE",
                "UVW",
                "FLAG_ROW",
                "DATA",
                "FLAG",
                "WEIGHT",
                "SIGMA",
                *(("WEIGHT_SPECTRUM",) if has_ws else ()),
            )
        }
    nchan_in, ncorr = full["FLAG"].shape[1:]
    chan_starts = split.chan_bins(nchan_in, int(chanbin))
    avg = p["averaging_time"] or int(chanbin) > 1
    with_ws = has_ws or avg
    desc, dminfo = split._main_desc(len(chan_starts), ncorr, with_ws)
    dst = w.default_ms(str(out), desc, dminfo)
    try:
        nout = len(starts)
        dst.addrows(nout)
        block = max(1, split.BLOCK_BYTES // max(1, nchan_in * ncorr * 21))
        ends = np.r_[starts[1:], rows.size]
        g0 = 0
        while g0 < nout:
            g1 = g0 + 1
            while g1 < nout and ends[g1] - starts[g0] <= block:
                g1 += 1
            r0, r1 = starts[g0], ends[g1 - 1]
            brows = rows[r0:r1]
            bstarts = starts[g0:g1] - r0
            bn = len(bstarts)
            put = {c: full[c][brows[bstarts]] for c in split.INT_COLUMNS}
            if not avg:
                for c in (
                    "TIME",
                    "INTERVAL",
                    "EXPOSURE",
                    "TIME_CENTROID",
                    "UVW",
                    "FLAG_ROW",
                    "DATA",
                    "FLAG",
                    "WEIGHT",
                    "SIGMA",
                ):
                    put[c] = full[c][brows]
                if has_ws:
                    put["WEIGHT_SPECTRUM"] = full["WEIGHT_SPECTRUM"][brows]
            else:
                data = full["DATA"][brows]
                flag = full["FLAG"][brows]
                if has_ws:
                    weight = full["WEIGHT_SPECTRUM"][brows].astype(np.float64)
                else:
                    wt = full["WEIGHT"][brows].astype(np.float64)
                    weight = np.broadcast_to(wt[:, None, :], flag.shape).copy()
                d, f, ws = split.average(
                    data.astype(np.complex128), flag, weight, bstarts, chan_starts
                )
                put["DATA"] = d.astype(data.dtype)
                put["FLAG"] = f
                put["WEIGHT_SPECTRUM"] = ws.astype(np.float32)
                rw = split._row_weight(ws, f)
                put["WEIGHT"] = rw.astype(np.float32)
                with np.errstate(divide="ignore"):
                    put["SIGMA"] = np.where(rw > 0, 1 / np.sqrt(rw), 0).astype(
                        np.float32
                    )
                tm, iv = full["TIME"][brows], full["INTERVAL"][brows]
                lo = np.minimum.reduceat(tm - iv / 2, bstarts)
                hi = np.maximum.reduceat(tm + iv / 2, bstarts)
                put["TIME"] = (lo + hi) / 2
                put["INTERVAL"] = hi - lo
                put["EXPOSURE"] = np.add.reduceat(full["EXPOSURE"][brows], bstarts)
                counts = np.diff(np.r_[bstarts, len(brows)])
                put["TIME_CENTROID"] = (
                    np.add.reduceat(full["TIME_CENTROID"][brows], bstarts) / counts
                )
                rw_in = np.where(flag, 0.0, weight).sum((1, 2))
                srw = np.add.reduceat(rw_in, bstarts)
                uvw_w = (
                    np.add.reduceat(full["UVW"][brows] * rw_in[:, None], bstarts)
                    / np.where(srw > 0, srw, 1)[:, None]
                )
                uvw_m = np.add.reduceat(full["UVW"][brows], bstarts) / counts[:, None]
                put["UVW"] = np.where((srw > 0)[:, None], uvw_w, uvw_m)
                put["FLAG_ROW"] = f.all((1, 2))
            for name, values in put.items():
                if name == "WEIGHT_SPECTRUM" and not with_ws:
                    continue
                dst.putcol(name, np.ascontiguousarray(values), startrow=g0, nrow=bn)
            g0 = g1
    finally:
        dst.close()


@pytest.mark.parametrize("with_ws", [True, False])
@pytest.mark.parametrize(
    "kwargs",
    [
        {"field": "SIM-TARGET", "scan": None, "chanbin": 1, "timebin": 0.0},
        {"field": None, "scan": "1,3", "chanbin": 1, "timebin": 0.0},
        {"field": None, "scan": None, "chanbin": 4, "timebin": 16.0},
        {"field": None, "scan": "1,3", "chanbin": 4, "timebin": 16.0},
    ],
)
def test_split_byte_identical_to_reference(
    split_ms_pair, tmp_path, monkeypatch, with_ws, kwargs
):
    ms = split_ms_pair[0] if with_ws else split_ms_pair[1]
    # Force multi-block splitting so block boundaries and `_block_reader` modes run.
    monkeypatch.setattr(split, "BLOCK_BYTES", 64 * 4 * 21 * 37)
    got_ms = tmp_path / "got.ms"
    ref_ms = tmp_path / "ref.ms"
    p = split.plan(ms, kwargs["field"], kwargs["scan"], kwargs["timebin"])
    assert set(p.keys()) == {"rows", "starts", "ddid", "averaging_time", "nrows_in"}
    split.split(ms, got_ms, **kwargs)
    _reference_split(ms, ref_ms, **kwargs)
    with core_ms.open_table(str(got_ms)) as tg, core_ms.open_table(str(ref_ms)) as tr:
        assert set(tg.columns) == set(tr.columns)
        for name in sorted(tr.columns):
            if name == "FLAG_CATEGORY":
                with pytest.raises(OSError, match="has no array"):
                    tg.getcol(name, 0, 1)
                continue
            _assert_col_exact(
                tg.getcol(name), tr.getcol(name), f"ws={with_ws}:{kwargs}:{name}"
            )
