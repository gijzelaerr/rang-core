# SPDX-License-Identifier: MIT
"""Issue #48 (research/calwt-48.md): `data.write_weights` writes CASA's
`initweights(wtmode='ones', dowtsp=True)` into the MS at apply. Off leaves
every stage hash and the weights as they were; it needs `data.weights:
uniform`; on, every row gets WEIGHT = SIGMA = WEIGHT_SPECTRUM = 1 (the column
added when absent) and FLAG and DATA are unchanged."""

import importlib.util
from pathlib import Path

import numpy as np
import pytest
from rang import core_config, core_ms, core_ms_write, core_writeback, initweights

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "w2_for_ww", ROOT / "tests/test_w2_commands.py"
)
w2 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(w2)

needs_writer = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


def _config(text="version: 1\n"):
    config, errors = core_config.resolve(core_config.loads(text))
    assert not errors
    return config


def test_off_leaves_every_stage_hash_unchanged():
    config = _config()
    assert config["data"]["write_weights"] is False
    without = {
        **config,
        "data": {k: v for k, v in config["data"].items() if k != "write_weights"},
    }
    on = {**config, "data": {**config["data"], "write_weights": True}}
    for stage in core_config.STAGE_SECTIONS:
        assert core_config.stage_hash(config, stage) == core_config.stage_hash(
            without, stage
        )
        assert core_config.stage_hash(on, stage) != core_config.stage_hash(
            config, stage
        )


def test_needs_uniform_weights():
    refused = core_config.refusals(
        _config("version: 1\ndata: {write_weights: true}\n"), ["apply"]
    )
    assert any(r.path == "data.write_weights" for r in refused)
    refused = core_config.refusals(
        _config("version: 1\ndata: {write_weights: true, weights: uniform}\n"),
        ["apply"],
    )
    assert not any(r.path == "data.write_weights" for r in refused)


def _columns(ms):
    with core_ms.open_table(ms) as t:
        names = t.colnames()
        return {
            c: t.getcol(c) for c in names if c in (*initweights.COLUMNS, "FLAG", "DATA")
        }


@needs_writer
@pytest.mark.parametrize("spectrum", ["weight", "sigma", None])
def test_ones_on_every_row(tmp_path, spectrum):
    ms = w2.make_ms(tmp_path / "x.ms", ncorr=4)
    with core_writeback.WriteBack(ms, stage="test") as w:
        if spectrum in ("weight", "sigma"):
            w.ensure_column(
                "WEIGHT_SPECTRUM",
                init=lambda s, n: np.full((n, *w.layout["cell"]), 3.0),
            )
        if spectrum == "sigma":
            w.ensure_column(
                "SIGMA_SPECTRUM", init=lambda s, n: np.full((n, *w.layout["cell"]), 0.5)
            )
        w.write("WEIGHT", 0, np.full((w.layout["nrows"], 4), 7.0, np.float32))
    before = _columns(ms)
    had_ws = "WEIGHT_SPECTRUM" in before
    with core_writeback.WriteBack(ms, stage="test") as w:
        summary = initweights.ones(w, chunk_rows=7)
    after = _columns(ms)
    assert summary["columns_added"] == ([] if had_ws else ["WEIGHT_SPECTRUM"])
    for c in ("WEIGHT", "SIGMA", "WEIGHT_SPECTRUM"):
        assert (after[c] == 1).all(), c
    assert ("SIGMA_SPECTRUM" in after) == (spectrum == "sigma")
    if spectrum == "sigma":
        assert (after["SIGMA_SPECTRUM"] == 1).all()
    assert np.array_equal(after["FLAG"], before["FLAG"])
    assert np.array_equal(after["DATA"], before["DATA"])
    assert summary["rows"] == len(after["WEIGHT"])


@needs_writer
def test_run_writes_ones_before_the_tables(tmp_path):
    import json

    ms = w2.make_ms(tmp_path / "x.ms", ncorr=4)
    extra = (
        "run: {stages: [flag, calibrate, apply]}\n"
        "data: {weights: uniform, write_weights: true}\n"
    )
    config = w2.write_config(tmp_path, extra)
    w2.cli("run", config, ms)
    after = _columns(ms)
    assert (after["WEIGHT"] == 1).all() and (after["SIGMA"] == 1).all()
    assert (after["WEIGHT_SPECTRUM"] == 1).all()
    path = ms.with_name(ms.name + ".rang-run") / "apply" / "summary.json"
    summary = json.loads(path.read_text(encoding="utf-8"))
    assert summary["weights_initialised"]["rows"] == len(after["WEIGHT"])
