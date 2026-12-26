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
    return {"name": name, "dtype": dtype, "shape": list(shape)}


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
        time = t.getcol("TIME")
    mark(ms, record(column(name, dtype)))
    other = shutil.copytree(ms, ms.with_name("copy.ms"))
    match = rf"copy.ms.*SNEL_PENDING.*apply to {name}.*A7.*snel apply.*from DATA"
    for readonly in (True, False):
        with core_ms_write.open_table(other, readonly=readonly) as t:
            with pytest.raises(OSError, match=match):
                t.getcol(name)
            with pytest.raises(OSError, match=match):
                t.getcol_rows(name, [5, 7, 2, 2])
            with pytest.raises(OSError, match=match):
                t.getcol(name, 3, chans=slice(4, 6))
            with pytest.raises(OSError, match=match):
                core_ms.read_array(other, t.getcol, name, 2, 1, allow_undefined=True)
            if not readonly:
                with pytest.raises(OSError, match=match):
                    t.getcell(name, 2)
            same(t.getcol("TIME"), time)
            with pytest.raises(OSError, match=match):
                t.getcol(name, 3, 2)
            with pytest.raises(OSError, match=match):
                t.getcol_rows(name, [])
            for cut in (slice(0, 3), slice(-2, None), slice(0, 8, 6), slice(1, 1)):
                with pytest.raises(OSError, match=match):
                    t.getcol(name, chans=cut)
                with pytest.raises(OSError, match=match):
                    t.getcol_rows(name, [8, 3, 3, 4], cut)
            with pytest.raises(OSError, match=match):
                t.iscelldefined(name, 3)
    with pytest.raises(OSError, match=match):
        core_ms_write.read_cells(other, name, 3)


def test_extension_correlation_slices_and_to_end(ms):
    mark(ms, record(column()))
    t = core.extension().MsTable(str(ms))
    for cut in ([(2, 1), (0, -1)], [(1, 1), (2, -1)]):
        with pytest.raises(OSError, match="A7"):
            t.read("DATA", 2, 1, cut)
        with pytest.raises(OSError, match="A7"):
            t.read_rows("DATA", np.array([2], np.uint64), cut)


def test_field_cache_hit_and_fill(ms):
    rows = np.arange(32)
    with core_fieldcache.active(ms, rows, rows * 0, {"DATA"}) as cache:
        with core_ms.open_table(ms) as t:
            t.getcol_rows("DATA", rows)
        assert cache.stats["hits"] == 1
        mark(ms, record(column()))
        for readonly in (True, False):
            with core_ms_write.open_table(ms, readonly=readonly) as t:
                with pytest.raises(OSError, match="A7"):
                    t.getcol("DATA", 2, 1)
                with pytest.raises(OSError, match="A7"):
                    t.getcol_rows("DATA", [5])
                with pytest.raises(OSError, match="A7"):
                    t.getcol("DATA", 2, 1, slice(5, 8))
                with pytest.raises(OSError, match="A7"):
                    cache.prefill(t, ["DATA"], [0])
        assert cache.stats["hits"] == 1
    with (
        core_fieldcache.active(ms, rows, rows * 0, {"DATA"}),
        core_ms.open_table(ms) as t,
        pytest.raises(OSError, match="A7"),
    ):
        t.getcol_rows("DATA", [3])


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
    mark(ms, record(column("WEIGHT_SPECTRUM", 7)))
    with core_ms.open_table(ms) as t:
        with pytest.raises(OSError, match="WEIGHT_SPECTRUM.*A7"):
            t.iscelldefined("WEIGHT_SPECTRUM", 0)
        with pytest.raises(OSError, match="WEIGHT_SPECTRUM.*A7"):
            core_pipeline._weight_spectrum_state(ms, t, np.zeros(32), (8, 4))
    with pytest.raises(OSError, match="WEIGHT_SPECTRUM.*A7"):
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
        with pytest.raises(OSError, match="container.ms.*A7"):
            t.getcol("DATA", 2, 2, slice(0, 2))


def test_row_weights_and_scalar_flags(ms):
    mark(ms, record(column("WEIGHT", 7, [4]), column("FLAG_ROW", 0, [])))
    with core_ms.open_table(ms) as t:
        for name in ("WEIGHT", "FLAG_ROW"):
            with pytest.raises(OSError, match="A7"):
                t.getcol(name, 3, 1)
        with pytest.raises(OSError, match="A7"):
            t.getcol("WEIGHT", chans=slice(2, 4))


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
        (record(column() | {"runs": []}), "unknown field"),
        (record(column(shape=[0, 8])), "invalid shape"),
        (record(column(shape=[4, 8, 1])), "invalid shape"),
        (record(column(dtype=-1)), "SNEL_PENDING"),
        (record(column("")), "empty"),
        (record(), "missing"),
        (record() | {"attempts": []}, "no attempts"),
        (record(column()) | {"row_digest": "F" * 64}, "row_digest"),
        (" " * 65536, "64 KiB"),
    ],
)
def test_invalid_keyword_fails_closed(ms, value, why):
    mark(ms, value)
    with pytest.raises(OSError, match=why):
        core_ms.open_table(ms)
    with pytest.raises(OSError, match=why):
        core_ms_write.read_cells(ms, "TIME")


@pytest.mark.parametrize(
    "second",
    [
        {"id": "A7", "operation": "test", "columns": [column("OTHER")]},
        {"id": "A8", "operation": "test", "columns": [column()]},
        {"id": "A8", "operation": " ", "columns": [column("OTHER")]},
    ],
)
def test_invalid_attempts(ms, second):
    p = record(column())
    p["attempts"].append(second)
    mark(ms, p)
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


def test_python_model_requires_matching_rerun(tmp_path, monkeypatch):
    ms = tiny_ms(tmp_path / "x.ms")
    sky = tmp_path / "sky"
    image = np.zeros((32, 32))
    image[16, 16] = 1.5
    write_fits(f"{sky}-model.fits", image, 2.0 / 3600, (0.0, -1.0))
    with core_ms_write.open_table(ms, readonly=False) as t:
        n = t.nrows()
        t.putcol("SCAN_NUMBER", np.arange(n, dtype=np.int32) % 2 + 1)
    old = np.full((n, 8, 4), 5 + 7j, np.complex64)
    with core_writeback.WriteBack(ms, stage="test") as w:
        w.ensure_column("MODEL_DATA", init="zero")
        w.write("MODEL_DATA", 0, old)

    def predict(scan=1, hi=7):
        core_model.write_model_data(
            ms, sky, 0, scans=[scan], channel_range=(1, hi), chunk_rows=24
        )

    # Construct a retry record independently from the Rust encoder. Use
    # the actual Python call text and selection from the uninterrupted run.
    p = record(column("MODEL_DATA")) | {"nrows": n, "row_digest": _row_digest(ms)}
    write = core_model._write_session

    def capture(w, pred, rows, *args):
        selection = np.array([len(rows), *rows, *pred["mapped"]], dtype="<u8")
        key = hashlib.sha256(selection.tobytes()).hexdigest()
        p["attempts"][0]["operation"] = f"model update {key} | {args[-1]}"
        return write(w, pred, rows, *args)

    with monkeypatch.context() as patch:
        patch.setattr(core_model, "_write_session", capture)
        predict()
    with core_ms.open_table(ms) as t:
        expected = t.getcol("MODEL_DATA")
    assert np.all(expected[::2, 1:7, 1:3] == 0)
    assert np.allclose(expected[::2, 1:7, 0], 1.5, atol=1e-5)
    same(expected[1::2], old[1::2])
    same(expected[:, [0, 7]], old[:, [0, 7]])
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("MODEL_DATA", old[24:], 24)
    mark(ms, p)
    with pytest.raises(OSError, match=r"MODEL_DATA.*rerun .*write_model_data.*sky"):
        cal_gain.gaincal(ms, weight_column=None)
    for opts in ({"scan": 2}, {"hi": 4}):
        with pytest.raises(OSError, match="MODEL_DATA.*A7"):
            predict(**opts)
        assert json.loads(_aipsio.table_keywords(ms)["SNEL_PENDING"]) == p
    predict()
    kw = _aipsio.table_keywords(ms)
    assert kw["SNEL_REV"] == 4 and "SNEL_PENDING" not in kw
    with core_ms.open_table(ms) as t:
        same(t.getcol("MODEL_DATA"), expected)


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
    with core_ms.open_table(seed) as t:
        data = t.getcol("DATA")
    shutil.copytree(seed, ms)
    assert core.extension().gemclean_main(args) == 0
    with core_ms.open_table(ms) as t:
        expected = t.getcol("MODEL_DATA")
    cuts = [
        ("begin after rename", 1),
        ("finish before rename", 1),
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
            with pytest.raises(OSError, match="SNEL_PENDING"):
                t.getcol("MODEL_DATA", 0, 1)
            with pytest.raises(OSError, match="SNEL_PENDING"):
                t.getcol("MODEL_DATA", chans=slice(5, 8))
            same(t.getcol("DATA"), data)
        assert core.extension().gemclean_main(args) == 0
        with core_ms.open_table(ms) as t:
            same(t.getcol("MODEL_DATA"), expected)
            same(t.getcol("DATA"), data)
        assert "SNEL_PENDING" not in _aipsio.table_keywords(ms)


@needs_test_bin
def test_joint_retry_checks_unselected_initialization_before_mark(tmp_path, capfd):
    """#669 and #682. A created column still needs every row zeroed on retry."""
    a = tiny_ms(tmp_path / "a.ms")
    b = shutil.copytree(a, tmp_path / "b.ms")
    with core_ms_write.open_table(b, readonly=False) as t:
        t.putcol("FIELD_ID", np.ones(t.nrows(), np.int32))
    sky = tmp_path / "sky"
    write_fits(f"{sky}-model.fits", np.eye(32), 2.0 / 3600, (0.0, -1.0))
    args = ["-predict", "-name", str(sky), "-field", "0", "-j", "1", str(a), str(b)]
    old = set(b.glob("table.f*_TSM*"))
    _kill_model(args, "schema after flush", 2)
    (tile,) = set(b.glob("table.f*_TSM*")) - old

    def snapshot():
        return {
            p: p.read_bytes() for ms in (a, b) for p in ms.rglob("*") if p.is_file()
        }

    before = snapshot()
    mode = tile.stat().st_mode
    tile.chmod(0o444)
    try:
        if os.access(tile, os.W_OK):
            pytest.skip("read-only tile is writable by this user")
        capfd.readouterr()
        assert core.extension().gemclean_main(args) == 2
        assert tile.name in capfd.readouterr().err
        assert snapshot() == before
    finally:
        tile.chmod(mode)
    assert core.extension().gemclean_main(args) == 0
    for ms in (a, b):
        assert "SNEL_PENDING" not in _aipsio.table_keywords(ms)
    with core_ms.open_table(b) as t:
        assert not t.getcol("MODEL_DATA").any()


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
                    with pytest.raises(OSError, match="SNEL_PENDING"):
                        t.getcol("MODEL_DATA", skip, 1)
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
