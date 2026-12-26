# SPDX-License-Identifier: MIT
"""P9 (research/p9-selfcal-io.md): each selfcal round's model predicted in
memory inside the solve (`core_model.ModelRows`) instead of written to
MODEL_DATA and read back; the cells, the solutions and the stage's products
bit for bit those of the column path. MS and model images are written
inside each test."""

import importlib.util
import json
import multiprocessing
import os
import sys
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest
from snel import (
    cal_chunks,
    cal_delay,
    cal_selfcal,
    core_chunks,
    core_cli,
    core_config,
    core_model,
    core_ms,
    core_ms_write,
)
from snel import core_pipeline as pipe
from snel import core_writeback as wb

ROOT = Path(__file__).resolve().parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"tests/{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


g6 = _load("test_g6_model")
c5 = _load("test_c5_selfcal")
io = _load("test_selfcal_io")

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
POSIX = pytest.mark.skipif(os.name != "posix", reason="POSIX only")


def small_blocks(monkeypatch, rows):
    """Predict blocks of `rows` rows in both paths (the binary's are 2^27
    cells), so that a solve spans several."""
    monkeypatch.setattr(core_model._core, "gemclean_block_rows", lambda nchan: rows)


def sky(path, centre, n=64, channels=1):
    """Model images at `path`: a point at the centre and two off it (so the
    visibilities' phases vary), `channels` of them."""
    for k in range(channels):
        image = np.zeros((n, n))
        image[n // 2, n // 2] = 2.0 + k
        image[n // 2 + 5, n // 2 - 3] = 0.7
        image[n // 2 - 9, n // 2 + 11] = 0.3 * (k + 1)
        name = f"{path}-model.fits" if channels == 1 else f"{path}-{k:04d}-model.fits"
        g6.write_fits(name, image, 2.0 / 3600, centre)


def column(ms, name):
    with core_ms.open_table(ms) as t:
        return t.getcol(name)


def expansion_predictor(tmp_path, channel_range=None):
    name = tmp_path / "m"
    sky(name, g6.CENTRE)
    return core_model._core.GemcleanPredictor(
        str(name),
        1,
        channel_range,
        1,
        1e-6,
        True,
        False,
        g6.CENTRE,
        np.linspace(1e9, 1.5e9, 8),
    )


def test_expansion_checks_before_writing(tmp_path):
    expand = expansion_predictor(tmp_path).expand_stokes_i
    vis = np.ones((3, 8), np.complex64)
    out = np.full((3, 8, 4), -1, np.complex64)
    for src, dst, a, b in [
        (vis, out, 1, 1),
        (vis, out, 4, 0),
        (vis, out, 0, 4),
        (vis.ravel(), out, 0, 3),
        (vis.reshape(4, 6), out, 0, 3),
        (vis, out[:-1], 0, 3),
        (vis, out.reshape(3, 4, 8), 0, 3),
        (vis[:, ::-1], out, 0, 3),
        (vis, out[::-1], 0, 3),
        (out[0].ravel()[:24].reshape(3, 8), out, 0, 3),
    ]:
        with pytest.raises(ValueError):
            expand(src, dst, a, b)
    with pytest.raises(TypeError):
        expand(vis.astype(np.complex128), out, 0, 3)
    with pytest.raises(ValueError, match="complete"):
        expansion_predictor(tmp_path, (1, 6)).expand_stokes_i(vis, out, 0, 3)
    out.flags.writeable = False
    with pytest.raises(ValueError):
        expand(vis, out, 0, 3)
    assert (out == -1).all()


@pytest.mark.parametrize("short", [0, 1])
@pytest.mark.parametrize(
    ("corr", "channel_range", "fast"),
    [
        ([9, 10, 11, 12], None, True),
        ([6, 8, 5, 7], None, True),
        ([9, 10, 11, 12], (2, 6), False),
        ([9, 12], None, False),
        ([1], None, False),
        ([1, 2, 3, 4], None, False),
    ],
)
def test_expansion_slices_and_replay(
    tmp_path, monkeypatch, corr, channel_range, fast, short
):
    small_blocks(monkeypatch, 7)
    ms = g6.make_ms(tmp_path / "x.ms")
    sky(tmp_path / "m", g6.CENTRE)
    freq, _, centre = core_model.band(ms, 0)
    monkeypatch.setattr(core_model, "band", lambda *_: (freq, corr, centre))
    rows = np.arange(g6.NROW)
    uvw = np.zeros((len(rows), 3))
    uvw[:, 0] = rows
    model = core_model.ModelRows(
        ms, tmp_path / "m", 0, rows, uvw, channel_range=channel_range
    )
    # Row-dependent bit patterns, including unmapped channels that must be ignored.
    bits = np.arange(len(rows) * g6.NCHAN * 2, dtype=np.uint32).reshape(len(rows), -1)
    bits[:, :5] = [0, 0x80000000, 0x7FC01234, 0xFF800042, 0x80000001]
    vis = bits.view(np.complex64)
    model.predict = lambda uvw: vis[uvw[:, 0].astype(int)]
    model.native = Mock(wraps=model.native)
    sel = model.selected
    expected = np.zeros((len(rows), g6.NCHAN, len(corr)), np.complex64)
    for hand in (model.a, model.b):
        expected[sel[:, None], model.mapped, hand] = vis[sel][:, model.mapped]

    # Offset source and destination slices, a masked row and a five-row tail.
    pos = np.r_[2, sel[1:7], 2, sel[-5:]]
    need = model.native.buffer_bytes(7) + (7 + 5 + 7) * g6.NCHAN * 8
    with model.replay_cache([pos], need - short):
        for _ in range(2):
            assert model(pos).tobytes() == expected[pos].tobytes()
        assert model.cache_hits == (0 if short else 2)
        assert model.blocks_predicted == (4 if short else 2)
    # Nonconsecutive destinations, repeated/reordered and gapped sources.
    for pos in [
        rows,
        sel[[0, 0, 2]],
        sel[[1, 0, 2]],
        sel[[0, 2]],
        rows[2::3],
        rows[:0],
    ]:
        assert model(pos).tobytes() == expected[pos].tobytes()
    assert model.native.expand_stokes_i.call_count == (4 if fast else 0)


@pytest.mark.skipif(
    sys.platform == "darwin" or "fork" not in multiprocessing.get_all_start_methods(),
    reason="requires fork after starting threads",
)
@pytest.mark.filterwarnings("ignore:.*fork.*:DeprecationWarning")
def test_expansion_after_fork(tmp_path):
    expand = expansion_predictor(tmp_path).expand_stokes_i
    vis = np.arange(40, dtype=np.complex64).reshape(5, 8)
    out = np.empty((5, 8, 4), np.complex64)
    expand(vis, out, 0, 3)  # start the pool in the parent

    def child():
        expected = np.zeros_like(out)
        expected[..., 1] = vis
        expected[..., 2] = vis
        expand(vis, out, 1, 2)
        assert out.tobytes() == expected.tobytes()

    proc = multiprocessing.get_context("fork").Process(target=child)
    proc.start()
    try:
        proc.join(30)
        assert proc.exitcode == 0
    finally:
        if proc.is_alive():
            proc.kill()
            proc.join()


@pytest.mark.parametrize("channels", [1, 2])
def test_the_rows_are_the_column_bits_in_any_order(tmp_path, monkeypatch, channels):
    small_blocks(monkeypatch, 7)
    ms = g6.make_ms(tmp_path / "x.ms")
    sky(tmp_path / "m", g6.CENTRE, channels=channels)
    kw = {"channels_out": channels}
    core_model.write_model_data(ms, tmp_path / "m", 0, stage="test", **kw)
    written = column(ms, "MODEL_DATA")
    # Every row of the MS: field 1's rows are outside the selection.
    rows = np.arange(g6.NROW)
    model = core_model.ModelRows(ms, tmp_path / "m", 0, rows, **kw)
    assert model.complete
    outside = np.arange(g6.NROW) % 3 == 2
    pos = np.random.default_rng(1).permutation(g6.NROW)
    for part in np.array_split(pos, 5):
        got = model(part)
        assert got.dtype == np.complex64 and got.shape == written[part].shape
        inside = ~outside[part]
        assert got[inside].tobytes() == written[part][inside].tobytes()
        assert not got[~inside].any()
    assert model.summary()["blocks"] == -(-40 // 7)
    # In row order each block is predicted once.
    again = core_model.ModelRows(ms, tmp_path / "m", 0, rows, **kw)
    assert (
        again(rows).tobytes()
        == np.where(outside[:, None, None], 0, written).astype(np.complex64).tobytes()
    )
    assert again.blocks_predicted == again.summary()["blocks"]


def test_a_channel_without_an_image_is_not_complete(tmp_path):
    ms = g6.make_ms(tmp_path / "x.ms")
    sky(tmp_path / "m", g6.CENTRE, channels=2)
    model = core_model.ModelRows(
        ms, tmp_path / "m", 0, np.arange(g6.NROW), channels_out=2, channel_range=(2, 6)
    )
    assert not model.complete
    with pytest.raises(ValueError, match="cover"):
        core_model.ModelRows(ms, tmp_path / "m", 0, np.arange(10))


def test_partial_band_only_loads_images_in_the_column_path(tmp_path):
    config, errors = core_config.resolve({"version": 1})
    assert not errors
    config["image"]["extra_args"] = ["-channel-range", "2", "6"]
    ctx = {"config": config, "info": {"cell": (8, 4)}}
    # No MS or FITS access until the write, which validates the range.
    assert pipe._selfcal_model_rows(ctx, 0, tmp_path / "m", np.arange(10)) is None


@pytest.mark.parametrize("single", [False, True])
def test_predictor_belongs_to_one_model_generation(tmp_path, monkeypatch, single):
    small_blocks(monkeypatch, 7)
    ms = g6.make_ms(tmp_path / "x.ms")
    name = tmp_path / "m"
    sky(name, g6.CENTRE, channels=2)
    kw = {"channels_out": 2, "single": single}
    core_model.write_model_data(ms, name, 0, stage="test", **kw)
    written = column(ms, "MODEL_DATA")
    rows = core_model.selected_rows(ms, 0)
    model = core_model.ModelRows(ms, name, 0, rows, **kw)
    # Replace the files in place before even the first nonempty prediction.
    for path in core_model.model_paths(name, 2):
        g6.write_fits(path, np.zeros((64, 64)), 2.0 / 3600, g6.CENTRE)
    pos = np.arange(len(rows))
    assert written[rows].any()
    assert model(pos).tobytes() == written[rows].tobytes()
    fresh = core_model.ModelRows(ms, name, 0, rows, **kw)
    assert not fresh(pos).any()


@pytest.mark.parametrize("single", [False, True])
def test_reused_predictor_clears_short_blocks_and_unmapped_channels(tmp_path, single):
    name = tmp_path / "m"
    sky(name, g6.CENTRE, channels=2)
    # Two unequal groups, one empty image, and channels outside the range.
    g6.write_fits(f"{name}-0000-model.fits", np.zeros((64, 64)), 2 / 3600, g6.CENTRE)
    freq = np.linspace(1e9, 1.5e9, 8)
    args = (str(name), 2, (1, 6), 1, 1e-6, True, single, g6.CENTRE)
    native = core_model._core.GemcleanPredictor(*args, freq)
    rng = np.random.default_rng(631)
    for n in (7, 2, 7):
        uvw = rng.uniform(-300, 300, (n, 3))
        got = np.full((n, 8), np.nan, np.complex64)
        fresh = np.zeros_like(got)
        core_model._core.gemclean_predict(*args, uvw, freq, fresh)
        native.predict(uvw, got)
        assert got.tobytes() == fresh.tobytes()
        assert not got[:, [0, 1, 2, 6, 7]].any()
        assert got[:, 5].any()
    with pytest.raises(ValueError, match="rows"):
        native.predict(uvw, got[:-1])


@pytest.mark.parametrize(
    ("keep_states", "start", "predictions"),
    [(True, None, 6), (False, None, 8), (True, "phase", 10)],
)
def test_sd_multiblock_replay_with_and_without_headroom(
    tmp_path, monkeypatch, keep_states, start, predictions
):
    # Two 90-row chunks. The first uses blocks 0,1 and the last 1,2,3.
    # Sd resumes the first from its states, or replays both without them.
    small_blocks(monkeypatch, 50)
    if not keep_states:
        monkeypatch.setattr(cal_chunks, "KEPT_STATE_BYTES", 0)
    term = {"name": "S", "type": "Sd", "solint": 3, "start": start}
    # First two full blocks plus one working block, or all four (last
    # short) when a phase solve precedes Sd or every chunk is replayed.
    kept_rows = 100 if keep_states and start is None else 180
    native = 2 * 64 * 64 * 8 + 50 * c5.NCHAN * 16
    states = cal_delay.state_bytes(50, 2, 1, c5.NCHAN, c5.NANT) if keep_states else 0
    need = native + states + (150 if kept_rows == 100 else 180) * c5.NCHAN * 8
    results = {}
    for arm in ("column", "tight", "room"):
        path = tmp_path / arm
        path.mkdir()
        ms, _, bins = c5.make_ms(path / "x.ms", "pa", noise=0.05)
        rows = np.arange(len(bins))
        sky(path / "m", c5.CENTRE)
        model = None
        if arm == "column":
            core_model.write_model_data(ms, path / "m", 0, stage="test")
            expected = column(ms, "MODEL_DATA")
        else:
            model = core_model.ModelRows(ms, path / "m", 0, rows)
        budget = core_chunks.ChainBudget(
            chunk_bytes=core_chunks.CHAIN_ROW_BYTES * len(rows)
            + core_chunks.CELL_BYTES["selfcal"] * 90 * c5.NCHAN * 4
            + need
            - int(arm == "tight"),  # one byte too little
            chunk_rows=90,
            cell_bytes=core_chunks.CELL_BYTES["selfcal"],
        )
        sol = cal_selfcal.solve(
            ms, term, rows=rows, field_id=0, input_column="DATA",
            model_column="MODEL_DATA", weight_column="WEIGHT", budget=budget, model=model,
        )  # fmt: skip
        with wb.WriteBack(ms, stage="test") as w:
            cal_selfcal.apply(
                w, sol, input_column="DATA", output_column="CORRECTED_DATA"
            )
        results[arm] = tuple(
            a.tobytes()
            for a in (
                sol.gains,
                sol.flags,
                sol.delays,
                sol.offsets,
                column(ms, "CORRECTED_DATA"),
                column(ms, "FLAG"),
            )
        )
        if model is not None:
            summary = model.summary()
            assert summary["blocks"] == 4
            # End of solve drops the pins, even if the caller keeps ModelRows.
            assert model(rows).tobytes() == expected.tobytes()
            assert model.blocks_predicted == summary["blocks_predicted"] + 4
            if arm == "tight":
                assert summary["blocks_predicted"] == predictions
                assert summary["cache_hits"] == summary["cache_bytes"] == 0
            else:
                assert summary["blocks_predicted"] == 4
                assert summary["cache_hits"] == predictions - 4
                assert summary["cache_bytes"] == kept_rows * c5.NCHAN * 8
    assert results["room"] == results["tight"] == results["column"]


def make_target(path, monkeypatch):
    """c5's MS with MODEL_DATA predicted from `sky` (several blocks)."""
    small_blocks(monkeypatch, 11)
    ms, _, row_block = c5.make_ms(path / "x.ms", "pa", noise=0.05)
    sky(path / "m", c5.CENTRE)
    core_model.write_model_data(ms, path / "m", 0, stage="test")
    return ms, np.arange(len(row_block))


@pytest.mark.parametrize("intervals", [None, 1, 2])
def test_averaged_solves_against_the_model_in_memory_are_bit_identical(
    tmp_path, monkeypatch, intervals
):
    ms, rows = make_target(tmp_path, monkeypatch)
    n = len(rows)
    budget = None if intervals is None else io.averaged_budget(n, intervals)
    terms = [{"type": "Sp", "solint": 3}, {"type": "Sa", "solint": 3}]
    with cal_chunks.AverageCache(tmp_path / "c1") as cache:
        present = [io.solve(ms, t, rows, budget, cache, "MODEL_DATA") for t in terms]
    with cal_chunks.AverageCache(tmp_path / "c2") as cache:
        memory = []
        for t in terms:
            model = core_model.ModelRows(ms, tmp_path / "m", 0, rows)
            sol = cal_selfcal.solve(
                ms, {"name": t["type"], **t}, rows=rows, field_id=0,
                input_column="DATA", model_column="MODEL_DATA",
                weight_column="WEIGHT", budget=budget, average_time=True,
                average_cache=cache, model=model,
            )  # fmt: skip
            memory.append(sol)
            # Each block once per solve: the replay's second pass reads scratch.
            assert model.blocks_predicted == model.summary()["blocks"]
    for a, b in zip(present, memory, strict=True):
        io.same(a, b)
    assert memory[0].settings["reads"] == {"DATA": n, "FLAG": n, "WEIGHT": n}
    assert memory[1].settings["reads"] == {"DATA": 0, "FLAG": n, "WEIGHT": n}
    assert memory[0].settings["model"] == "in memory"
    assert memory[0].settings["model_column"] is None


@pytest.mark.parametrize(
    "term", [{"type": "Sa", "solint": 3}, {"type": "Sd", "solint": 3}]
)
def test_unaveraged_and_chunked_solves_are_bit_identical(tmp_path, monkeypatch, term):
    ms, rows = make_target(tmp_path, monkeypatch)
    kw = {
        "rows": rows, "field_id": 0, "input_column": "DATA", "model_column": "MODEL_DATA",
        "weight_column": "WEIGHT",
    }  # fmt: skip
    budget = core_chunks.ChainBudget(
        chunk_bytes=core_chunks.CHAIN_ROW_BYTES * len(rows)
        + core_chunks.CELL_BYTES["chain"] * 15 * 3 * c5.NCHAN * 4
    )
    for b in (None, budget):
        present = cal_selfcal.solve(ms, {"name": "S", **term}, budget=b, **kw)
        model = core_model.ModelRows(ms, tmp_path / "m", 0, rows)
        memory = cal_selfcal.solve(
            ms, {"name": "S", **term}, budget=b, model=model, **kw
        )
        assert np.array_equal(present.gains, memory.gains)
        assert np.array_equal(present.flags, memory.flags)
        assert present.iterations == memory.iterations


def test_write_model_is_off_by_default_and_out_of_the_hash():
    config, errors = core_config.resolve({"version": 1})
    assert not errors
    assert config["selfcal"]["write_model"] is False
    assert core_config.HASH_DEFAULTS["selfcal"]["write_model"] is False


@POSIX
def test_the_stage_gives_the_column_paths_products(tmp_path):
    results = {}
    for arm, extra in (("column", "  write_model: true\n"), ("memory", "")):
        (tmp_path / arm).mkdir()
        ms, _, _ = c5.make_ms(tmp_path / arm / "x.ms", "pa", noise=0.05)
        config = c5.write_config(
            tmp_path / arm,
            "  average_time: true\n"
            + extra
            + "data: {weights: uniform, chunk_rows: 15}\n",
        )
        with wb.WriteBack(ms, stage="test") as w:
            w.ensure_column("CORRECTED_DATA", init="data")
        run = pipe.RunDir(Path(str(ms) + ".snel-run"), ms)
        with run.locked():
            run.state["stages"]["apply"] = {"status": "done", "finished": "t1"}
            run.save()
        core_cli.dispatch(["selfcal", str(config), str(ms)])
        summary = json.loads((run.path / "selfcal" / "summary.json").read_text())
        (field,) = summary["fields"]
        stores = [
            cal_selfcal.read_store(r["store"], r["term"]["type"])[0]
            for r in field["rounds"]
        ]
        with core_ms.open_table(ms) as t:
            names = set(t.colnames())
        results[arm] = (
            field,
            stores,
            [column(ms, c) for c in ("CORRECTED_DATA", "CORRECTED_1GC", "FLAG")],
            names,
        )
    (fc, gc, cc, nc), (fm, gm, cm, nm) = results["column"], results["memory"]
    assert "MODEL_DATA" in nc and "MODEL_DATA" not in nm
    for r in fm["rounds"]:
        assert r["model"]["in_memory"] is True
        assert "MODEL_DATA" not in r["solve"]["settings"]["reads"]
    for r in fc["rounds"]:
        assert "in_memory" not in r["model"]
    for a, b in zip(gc, gm, strict=True):
        assert np.array_equal(a, b)
    for a, b in zip(cc, cm, strict=True):
        assert np.array_equal(a, b)
