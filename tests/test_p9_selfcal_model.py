# SPDX-License-Identifier: MIT
"""P9 (research/p9-selfcal-io.md): each selfcal round's model predicted in
memory inside the solve (`core_model.ModelRows`) instead of written to
MODEL_DATA and read back; the cells, the solutions and the stage's products
bit for bit those of the column path. MS and model images are written
inside each test."""

import importlib.util
import json
import os
from pathlib import Path

import numpy as np
import pytest
from rang import (
    cal_chunks,
    cal_selfcal,
    core_cli,
    core_config,
    core_model,
    core_ms,
    core_ms_write,
)
from rang import core_pipeline as pipe
from rang import core_writeback as wb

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
    from rang import core_chunks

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
        run = pipe.RunDir(Path(str(ms) + ".rang-run"), ms)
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
