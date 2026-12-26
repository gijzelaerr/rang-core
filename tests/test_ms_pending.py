# SPDX-License-Identifier: MIT
"""#682. MAIN read guards and GeMClean model repair."""

import hashlib
import json
import os
import shutil
import subprocess

import numpy as np
import pytest
from snel import (
    applycal,
    cal_gain,
    core,
    core_fieldcache,
    core_model,
    core_ms,
    core_ms_write,
    core_pipeline,
    core_writeback,
    lightcurve,
    line_stage,
)
from snel.formats import _aipsio
from test_c4b_applycal import NROW, g_table, make_ms
from test_g6_model import write_fits
from test_g8_gemclean import tiny_ms
from test_spectrum_columns_592 import w1


@pytest.fixture
def ms(tmp_path):
    return w1.make_ms(tmp_path / "tiny.ms", 32, 8, ncorr=4, seed=682)


def column(name="DATA", dtype=9, shape=(4, 8)):
    return {
        "name": name,
        "dtype": dtype,
        "shape": shape,
        # Only rows 2 and 5, channels 3 and 4, correlations 1 and 3.
        "runs": [{"rows": [2, 8], "bitmap": [9], "channels": [[3, 5, 10]]}],
    }


def record(*columns):
    return {
        "version": 1,
        "nrows": 32,
        "row_digest": "0" * 64,
        "attempts": [{"id": "A7", "operation": "apply", "columns": list(columns)}],
    }


def mark(ms, value):
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putkeyword(
            "SNEL_PENDING", json.dumps(value) if isinstance(value, dict) else value
        )


def same(a, b):
    assert a.shape == b.shape and a.dtype == b.dtype and a.tobytes() == b.tobytes()


@pytest.mark.parametrize("name,dtype", [("DATA", 9), ("FLAG", 0)])
def test_tiled_and_standard_reads(ms, name, dtype):
    with core_ms.open_table(ms) as t:
        clean = t.getcol(name)
        time = t.getcol("TIME")
    mark(ms, record(column(name, dtype)))
    other = shutil.copytree(ms, ms.with_name("copy.ms"))
    match = rf"copy.ms.*SNEL_PENDING.*apply to {name}.*row 2.*\[3,5\).*A7.*snel apply.*from DATA"
    for readonly in (True, False):
        with core_ms_write.open_table(other, readonly=readonly) as t:
            with pytest.raises(OSError, match=match):
                t.getcol(name)
            with pytest.raises(OSError, match=match):
                t.getcol_rows(name, [5, 7, 2, 2])
            with pytest.raises(OSError, match="row 5.*channels " + r"\[4,5\)"):
                t.getcol(name, 3, chans=slice(4, 6))
            with pytest.raises(OSError, match=match):
                core_ms.read_array(other, t.getcol, name, 2, 1, allow_undefined=True)
            if not readonly:
                with pytest.raises(OSError, match=match):
                    t.getcell(name, 2)
            same(t.getcol("TIME"), time)
            same(t.getcol(name, 3, 2), clean[3:5])
            same(t.getcol_rows(name, [8, 3, 3, 4]), clean[[8, 3, 3, 4]])
            same(t.getcol_rows(name, []), clean[:0])
            for cut in (
                slice(0, 3),
                slice(5, None),
                slice(-2, None),
                slice(0, 8, 6),
                slice(1, 1),
            ):
                same(t.getcol(name, chans=cut), clean[:, cut])
                same(t.getcol_rows(name, [5, 2], cut), clean[[5, 2], cut])
            assert t.iscelldefined(name, 3)
    with pytest.raises(OSError, match=match):
        core_ms_write.read_cells(other, name, 2)
    same(core_ms_write.read_cells(other, name, 3)[0], clean[3])


def test_extension_correlation_slices_and_to_end(ms):
    with core_ms.open_table(ms) as t:
        clean = t.getcol("DATA")
    mark(ms, record(column()))
    t = core.extension().MsTable(str(ms))
    for read in (
        lambda cut: t.read("DATA", 2, 1, cut),
        lambda cut: t.read_rows("DATA", np.array([2], np.uint64), cut),
    ):
        same(core_ms._decode(*read([(2, 1), (0, -1)])), clean[2:3, :, 2:3])
        with pytest.raises(OSError, match="A7"):
            read([(1, 1), (2, -1)])


def test_field_cache_hit_and_fill(ms):
    rows = np.arange(32)
    with core_fieldcache.active(ms, rows, rows * 0, {"DATA"}) as cache:
        with core_ms.open_table(ms) as t:
            clean = t.getcol_rows("DATA", rows)
        assert cache.stats["hits"] == 1
        mark(ms, record(column()))
        for readonly in (True, False):
            with core_ms_write.open_table(ms, readonly=readonly) as t:
                with pytest.raises(OSError, match="A7"):
                    t.getcol("DATA", 2, 1)
                with pytest.raises(OSError, match="A7"):
                    t.getcol_rows("DATA", [5])
                same(t.getcol("DATA", 2, 1, slice(5, 8)), clean[2:3, 5:])
                assert not cache.prefill(t, ["DATA"], [0])
        assert cache.stats["hits"] == 1
    with (
        core_fieldcache.active(ms, rows, rows * 0, {"DATA"}),
        core_ms.open_table(ms) as t,
    ):
        same(t.getcol_rows("DATA", [3]), clean[[3]])


def test_missing_column_is_not_a_default(ms):
    mark(ms, record(column("CORRECTED_DATA"), column("WEIGHT_SPECTRUM", 7)))
    for readonly in (True, False):
        with core_ms_write.open_table(ms, readonly=readonly) as t:
            assert "CORRECTED_DATA" not in t.colnames()
            for name in ("CORRECTED_DATA", "WEIGHT_SPECTRUM"):
                with pytest.raises(OSError, match=f"{name}.*A7"):
                    t.getcol(name)
                with pytest.raises(OSError, match=f"{name}.*A7"):
                    t.iscelldefined(name, 2)
                if not readonly:
                    with pytest.raises(OSError, match=f"{name}.*A7"):
                        t.getcell(name, 2)
            assert t.getcol("DATA").shape == (32, 8, 4)
    with pytest.raises(OSError, match="CORRECTED_DATA.*A7"):
        core_ms_write.read_cells(ms, "CORRECTED_DATA", 2)
    with pytest.raises(OSError, match="CORRECTED_DATA.*A7"):
        line_stage._image_data_column(ms)
    with pytest.raises(OSError, match="CORRECTED_DATA.*A7"):
        lightcurve._columns(ms, None, None)
    with pytest.raises(OSError, match="WEIGHT_SPECTRUM.*A7"):
        core_writeback.solve_column(ms, "WEIGHT_SPECTRUM")
    with pytest.raises(OSError, match="WEIGHT_SPECTRUM.*A7"):
        core_pipeline.inspect_ms(ms)
    assert lightcurve._columns(ms, "DATA", None, "unit") == ("DATA", None, None)


def test_undefined_sample_cannot_authorise_weight_fallback(ms):
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.addcols(
            core_ms_write.makearrcoldesc(
                "WEIGHT_SPECTRUM", 0.0, ndim=2, valuetype="float"
            )
        )
    c = column("WEIGHT_SPECTRUM", 7)
    c["runs"] = [{"rows": [1, 2], "channels": [[0, 8, 15]]}]
    mark(ms, record(c))
    with core_ms.open_table(ms) as t:
        assert not t.iscelldefined("WEIGHT_SPECTRUM", 0)
        with pytest.raises(OSError, match="row 1.*A7"):
            core_pipeline._weight_spectrum_state(ms, t, np.zeros(32), (8, 4))
    with pytest.raises(OSError, match="row 1.*A7"):
        core_writeback.solve_column(ms, "WEIGHT_SPECTRUM")


def test_weighted_apply_checks_planned_spectrum_before_fallback(tmp_path):
    path = make_ms(tmp_path / "weighted.ms")
    gain = g_table(path)
    mark(path, record(column("SIGMA_SPECTRUM", 7)) | {"nrows": NROW})
    with pytest.raises(OSError, match="SIGMA_SPECTRUM.*A7"):
        applycal.applycal(path, [gain], calwt=[True])
    with core_ms.open_table(path) as t:
        assert "CORRECTED_DATA" not in t.colnames()


def test_only_public_main_keyword_counts(ms):
    with core_ms.open_table(ms) as t:
        before = t.getcol("DATA")
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcolkeyword("DATA", "SNEL_PENDING", "{")
        t.putkeyword("UNRELATED", {"SNEL_PENDING": "not a mark"})
    with core_ms.open_table(ms) as t:
        same(t.getcol("DATA"), before)


def test_multifile_cell_reader_and_sliced_retry(tmp_path):
    path = tmp_path / "container.ms"
    data = (
        np.arange(32 * 8 * 4, dtype=np.float32).astype(np.complex64).reshape(32, 8, 4)
    )
    desc = core_ms_write.makearrcoldesc("DATA", 0j, ndim=2, valuetype="complex")
    with core_ms_write.create_table(path, [desc], nrow=32, multifile=True) as t:
        t.putcol("DATA", data)
    mark(path, record(column()))
    with pytest.raises(OSError, match="container.ms.*A7"):
        core_ms_write.read_cells(path, "DATA", 2)
    with core_ms_write.open_table(path, readonly=False) as t:
        with pytest.raises(OSError, match="container.ms.*A7"):
            t.getcol("DATA")
        same(t.getcol("DATA", 2, 2, slice(0, 2)), data[2:4, :2])


def test_row_and_scalar_masks(ms):
    weight, flag = column("WEIGHT", 7, [4]), column("FLAG_ROW", 0, [])
    for c, bits in ((weight, 2), (flag, 1)):
        c["runs"][0]["channels"] = [[0, 1, bits]]
    mark(ms, record(weight, flag))
    with core_ms.open_table(ms) as t:
        for name in ("WEIGHT", "FLAG_ROW"):
            with pytest.raises(OSError, match="A7"):
                t.getcol(name)
            assert len(t.getcol(name, 3, 1)) == 1
        assert t.getcol("WEIGHT", chans=slice(2, 4)).shape == (32, 2)


@pytest.mark.parametrize(
    "value,why",
    [
        (123, "string"),
        ("{", "SNEL_PENDING"),
        ({"version": 99}, "unknown version"),
        (record(column()) | {"nrows": 31}, "row count"),
        (record(column()) | {"row_digest": ""}, "row_digest"),
        (record(column(dtype=7)), "type"),
        (record(column(shape=[4, 9])), "shape"),
        (record(column(), column()), "duplicate"),
        (" " * (1 << 20), "1 MiB"),
    ],
)
def test_invalid_keyword_fails_closed(ms, value, why):
    mark(ms, value)
    with pytest.raises(OSError, match=why):
        core_ms.open_table(ms)
    with pytest.raises(OSError, match=why):
        core_ms_write.read_cells(ms, "TIME")


@pytest.mark.parametrize(
    "rows,channels,bitmap",
    [
        ([[0, 33]], [[0, 1, 1]], []),
        ([[3, 3]], [[0, 1, 1]], []),
        ([[1, 4], [2, 5]], [[0, 1, 1]], []),
        ([[2, 3], [0, 1]], [[0, 1, 1]], []),
        ([[0, 1]], [[2, 9, 1]], []),
        ([[0, 1]], [[0, 2, 1], [1, 4, 2]], []),
        ([[0, 1]], [[0, 1, 16]], []),
        ([[0, 1]], [[0, 1, 0]], []),
        ([[0, 9]], [[0, 1, 1]], [1]),
        ([[0, 2]], [[0, 1, 1]], [4]),
        ([[0, 2]], [[0, 1, 1]], [0]),
    ],
)
def test_inconsistent_coverage(ms, rows, channels, bitmap):
    c = column()
    c["runs"] = [{"rows": r, "channels": channels, "bitmap": bitmap} for r in rows]
    mark(ms, record(c))
    with pytest.raises(OSError, match="SNEL_PENDING"):
        core_ms.open_table(ms)


def _row_digest(ms):
    names = [
        "TIME",
        "ANTENNA1",
        "ANTENNA2",
        "FIELD_ID",
        "DATA_DESC_ID",
        "SCAN_NUMBER",
        "ARRAY_ID",
        "OBSERVATION_ID",
        "FEED1",
        "FEED2",
    ]
    with core_ms.open_table(ms) as t:
        rows = np.empty(
            t.nrows, dtype=[(n, "<f8" if n == "TIME" else "<i4") for n in names]
        )
        for name in names:
            rows[name] = t.getcol(name)
    return hashlib.sha256(rows.tobytes()).hexdigest()


@pytest.mark.parametrize("python", [True, False])
def test_model_partial_repair_and_gaincal(tmp_path, python):
    ms = tiny_ms(tmp_path / "x.ms")
    sky = tmp_path / "sky"
    image = np.zeros((32, 32))
    image[16, 16] = 1.5
    write_fits(f"{sky}-model.fits", image, 2.0 / 3600, (0.0, -1.0))
    with core_ms_write.open_table(ms, readonly=False) as t:
        n = t.nrows()
        t.putcol("SCAN_NUMBER", np.arange(n, dtype=np.int32) % 2 + 1)
    with core_writeback.WriteBack(ms, stage="test") as w:
        w.ensure_column("MODEL_DATA", init="zero")
        w.write("MODEL_DATA", 0, np.full((n, 8, 4), 5 + 7j, np.complex64))

    def predict(scan, lo, hi):
        if python:
            core_model.write_model_data(
                ms, sky, 0, scans=[scan], channel_range=(lo, hi), chunk_rows=24
            )
        else:
            assert (
                core.extension().gemclean_main(
                    [
                        "-predict",
                        "-name",
                        str(sky),
                        "-j",
                        "1",
                        "-wgridder-accuracy",
                        "1e-6",
                        "-scans",
                        str(scan),
                        "-channel-range",
                        str(lo),
                        str(hi),
                        str(ms),
                    ]
                )
                == 0
            )

    c = column("MODEL_DATA")
    c["runs"] = [{"rows": [0, n], "channels": [[1, 7, 15]]}]
    p = record(c) | {"nrows": n, "row_digest": _row_digest(ms)}
    p["attempts"][0]["operation"] = (
        f"model update original | gemclean -predict -name {sky} -channel-range 1 7 {ms}"
    )
    mark(ms, p)
    with pytest.raises(
        OSError, match=r"MODEL_DATA.*gemclean -predict .*sky -channel-range 1 7"
    ):
        cal_gain.gaincal(ms, weight_column=None)
    predict(1, 1, 4)
    with core_ms.open_table(ms) as t:
        a = t.getcol("MODEL_DATA", 0, 1, slice(1, 4))
        assert np.all(a[..., 1:3] == 0) and np.allclose(a[..., 0], 1.5, atol=1e-5)
        assert np.all(t.getcol("MODEL_DATA", chans=slice(0, 1)) == 5 + 7j)
        for row, channel in [(1, 1), (0, 4)]:
            with pytest.raises(OSError, match="A7"):
                t.getcol("MODEL_DATA", row, 1, slice(channel, channel + 1))
    predict(1, 4, 7)
    predict(2, 1, 7)
    kw = _aipsio.table_keywords(ms)
    assert kw["SNEL_REV"] == 6 and "SNEL_PENDING" not in kw
    with core_ms.open_table(ms) as t:
        done = t.getcol("MODEL_DATA")
        assert np.all(done[:, [0, 7]] == 5 + 7j)
        assert np.all(done[:, 1:7, 1:3] == 0)


def test_python_model_rejects_changed_row_identity_before_add(tmp_path):
    ms = tiny_ms(tmp_path / "a.ms")
    sky = tmp_path / "sky"
    write_fits(f"{sky}-model.fits", np.eye(32), 2.0 / 3600, (0.0, -1.0))
    with core_ms.open_table(ms) as t:
        n = t.nrows
        time = t.getcol("TIME", 0, 1)
    p = record(column("OTHER", shape=[4, 8])) | {
        "nrows": n,
        "row_digest": _row_digest(ms),
    }
    mark(ms, p)
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("TIME", time + 1.0, 0)
    before = (ms / "table.dat").read_bytes()
    with pytest.raises(OSError, match="ordered row identifiers changed"):
        core_model.write_model_data(ms, sky, 0, column="ALT_SKY")
    assert (ms / "table.dat").read_bytes() == before
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("TIME", time, 0)
    core_model.write_model_data(ms, sky, 0, column="ALT_SKY")
    kw = _aipsio.table_keywords(ms)
    assert kw["SNEL_REV"] == 2 and json.loads(kw["SNEL_PENDING"]) == p
    with core_ms.open_table(ms) as t:
        assert np.any(t.getcol("ALT_SKY") != 0)


def test_joint_preflight_before_mark_or_add(tmp_path):
    a = tiny_ms(tmp_path / "a.ms")
    b = shutil.copytree(a, tmp_path / "b.ms")
    image = np.eye(32)
    write_fits(tmp_path / "m-model.fits", image, 2.0 / 3600, (0.0, -1.0))
    opts = [
        "-predict",
        "-name",
        str(tmp_path / "m"),
        "-model-column",
        "CUSTOM",
        "-j",
        "1",
        str(a),
    ]
    with core_ms_write.open_table(b, readonly=False) as t:
        t.addcols(
            core_ms_write.makearrcoldesc("CUSTOM", 0.0, shape=[8, 4], valuetype="float")
        )
    before = [
        (ms / file).read_bytes()
        for ms in (a, b)
        for file in ("table.dat", "table.lock")
    ]
    for bad in (str(b), str(a) + "/."):
        assert core.extension().gemclean_main([*opts, bad]) == 2
        assert before == [
            (ms / file).read_bytes()
            for ms in (a, b)
            for file in ("table.dat", "table.lock")
        ]


def _kill_model(args, at, hit=1):
    with subprocess.Popen(
        [
            os.environ["MODEL_TEST_BIN"],
            "--exact",
            "gemclean::predict::tests::interrupted_child",
            "--nocapture",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        env=dict(
            os.environ,
            MODEL_TEST_ARGS=json.dumps(args),
            MODEL_KILL_AT=at,
            MODEL_HIT=str(hit),
        ),
    ) as child:
        try:
            for line in child.stdout:
                if line.strip().endswith("MODEL PAUSED"):
                    break
            else:
                pytest.fail(f"did not reach {at} {hit}")
        finally:
            child.kill()
            child.wait(timeout=15)


needs_test_bin = pytest.mark.skipif(
    not os.environ.get("MODEL_TEST_BIN"),
    reason="set MODEL_TEST_BIN to the cargo test --lib executable for cross-language kills",
)


@needs_test_bin
@pytest.mark.parametrize("existing", [True, False])
@pytest.mark.parametrize("predict_only", [True, False])
def test_killed_gemclean_refuses_gaincal(tmp_path, existing, predict_only):
    """Use the Rust unit test's barrier. No fault injection in shipped binaries."""
    seed = tiny_ms(tmp_path / "seed.ms")
    ms = tmp_path / "live.ms"
    sky = tmp_path / "sky"
    image = np.zeros((64, 64))
    image[32, 32] = 1.5
    write_fits(f"{sky}-model.fits", image, 4.0 / 3600, (0.0, -1.0))
    args = (
        ["-predict"]
        if predict_only
        else [
            "-size",
            "64",
            "64",
            "-scale",
            "4asec",
            "-niter",
            "2",
            "-weight",
            "natural",
        ]
    )
    args += ["-j", "1", "-name", str(sky), "-channel-range", "1", "5", str(ms)]
    with core_ms_write.open_table(seed, readonly=False) as t:
        n = t.nrows()
        ant = t.getcol("ANTENNA2").copy()
        ant[0] = t.getcol("ANTENNA1", 0, 1)[0]
        t.putcol("ANTENNA2", ant)
    if existing:
        with core_writeback.WriteBack(seed, stage="test") as w:
            w.ensure_column("MODEL_DATA", init="zero")
            w.write("MODEL_DATA", 0, np.full((n, 8, 4), 5 + 7j, np.complex64))
    shutil.copytree(seed, ms)
    assert core.extension().gemclean_main(args) == 0
    with core_ms.open_table(ms) as t:
        expected = t.getcol("MODEL_DATA")
    cuts = [
        ("begin after rename", 1),
        ("finish before rename", 1),
        ("verify before", 1),
        ("verify after", 1),
        ("data before sync", 1),
        ("data after sync", 1),
    ]
    if not existing:
        cuts.extend(
            (at, 1)
            for at in (
                "add before",
                "add after",
                "schema before flush",
                "schema before rename",
                "schema after rename",
                "schema after flush",
            )
        )
    last = (n - 1 + 31) // 32 + int(not existing)
    for hit in (1, last):
        cuts.extend(
            (at, hit)
            for at in (
                "put before",
                "put after",
                "chunk before flush",
                "chunk after flush",
            )
        )
    for at, hit in cuts:
        shutil.rmtree(ms)
        shutil.copytree(seed, ms)
        _kill_model(args, at, hit)
        assert (
            _row_digest(ms)
            == json.loads(_aipsio.table_keywords(ms)["SNEL_PENDING"])["row_digest"]
        )
        with pytest.raises(
            OSError, match=r"MODEL_DATA.*rerun .gemclean .*channel-range 1 5"
        ):
            cal_gain.gaincal(ms, weight_column=None)
        with core_ms.open_table(ms) as t:
            with pytest.raises(OSError, match="SNEL_PENDING"):
                t.getcol("MODEL_DATA", 1, 1, slice(1, 2))
            if existing:
                same(t.getcol("MODEL_DATA", 0, 1), expected[:1])
                same(t.getcol("MODEL_DATA", chans=slice(5, 8)), expected[:, 5:])
            t.getcol("DATA")
        assert core.extension().gemclean_main(args) == 0
        with core_ms.open_table(ms) as t:
            same(t.getcol("MODEL_DATA"), expected)
        assert "SNEL_PENDING" not in _aipsio.table_keywords(ms)


@needs_test_bin
def test_joint_kill_local_rows_and_gaincal(tmp_path):
    seed = tiny_ms(tmp_path / "seed.ms")
    a, b = tmp_path / "a.ms", tmp_path / "b.ms"
    sky = tmp_path / "two fields"
    image = np.zeros((64, 64))
    image[32, 32] = 1.5
    write_fits(f"{sky}-model.fits", image, 4.0 / 3600, (0.0, -1.0))
    args = ["-predict", "-name", str(sky), "-j", "1", str(a), str(b)]
    with core_writeback.WriteBack(seed, stage="test") as w:
        w.ensure_column("MODEL_DATA", init="zero")
    expected = {}
    for cut in (None, "begin after rename", "finish after rename"):
        for skip, ms in enumerate((a, b)):
            if ms.exists():
                shutil.rmtree(ms)
            shutil.copytree(seed, ms)
            with core_ms_write.open_table(ms, readonly=False) as t:
                one = t.getcol("ANTENNA1", skip, 1)
                t.putcol("ANTENNA2", one, skip)
        if cut:
            _kill_model(args, cut, 2 if cut.startswith("begin") else 1)
            ids = set()
            for skip, ms in enumerate((a, b)):
                if cut.startswith("finish") and ms == a:
                    with core_ms.open_table(ms) as t:
                        same(t.getcol("MODEL_DATA"), expected[ms])
                    continue
                p = json.loads(_aipsio.table_keywords(ms)["SNEL_PENDING"])
                ids.add(p["attempts"][0]["id"])
                with pytest.raises(OSError, match="SNEL_PENDING.*a.ms.*b.ms"):
                    cal_gain.gaincal(ms, weight_column=None)
                with core_ms.open_table(ms) as t:
                    same(t.getcol("MODEL_DATA", skip, 1), expected[ms][skip : skip + 1])
                    with pytest.raises(OSError, match="SNEL_PENDING"):
                        t.getcol("MODEL_DATA", 1 - skip, 1)
            assert len(ids) == 1
        assert core.extension().gemclean_main(args) == 0
        for ms in (a, b):
            assert "SNEL_PENDING" not in _aipsio.table_keywords(ms)
            with core_ms.open_table(ms) as t:
                result = t.getcol("MODEL_DATA")
                if cut:
                    same(result, expected[ms])
                else:
                    expected[ms] = result
