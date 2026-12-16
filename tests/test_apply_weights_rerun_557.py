# SPDX-License-Identifier: MIT
"""Issue #557: a forced apply starts from the weights its last attempt
started from, as it does for the flags. Weights that attempt wrote
(data.write_weights, calwt, apply.reweight) are put back first, the
replaced ones saved as a `rang_rerun_` weight version."""

import importlib.util
import shutil
from pathlib import Path

import numpy as np
import pytest
from rang import core_ms, core_ms_write, core_pipeline
from rang.formats import weightversions

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "w2_for_557", ROOT / "tests/test_w2_commands.py"
)
w2 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(w2)

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
STAGES = "run: {stages: [flag, calibrate, apply]}\n"
REWEIGHT = "apply: {reweight: {mode: stokes_v, chanbin: 4, minsamp: 4, smooth: 0}}\n"
WRITE = "data: {write_weights: true, weights: uniform}\n"


def _weights(ms):
    with core_ms.open_table(ms) as t:
        have = t.colnames()
        return {c: t.getcol(c) for c in weightversions.COLUMNS if c in have}


def _same(a, b):
    assert set(a) == set(b)
    for c in a:
        assert a[c].tobytes() == b[c].tobytes(), c


def _apply_entry(ms):
    import json

    run = core_pipeline.default_run_dir(ms)
    state = json.loads((run / "state.json").read_text(encoding="utf-8"))
    return state["stages"]["apply"]


@pytest.fixture
def fresh(tmp_path):
    """make(name, extra): a new MS run with flag, calibrate, apply."""

    def make(name, extra):
        work = tmp_path / name
        work.mkdir()
        ms = w2.make_ms(work / "x.ms", ncorr=4)
        config = w2.write_config(work, STAGES + extra)
        w2.cli("run", config, ms)
        return ms, work

    return make


@pytest.mark.parametrize("first", [REWEIGHT, WRITE])
def test_forced_apply_with_the_weight_option_off_starts_from_the_archive(fresh, first):
    expected = _weights(fresh("plain", "")[0])
    ms, work = fresh("rerun", first)
    changed = _weights(ms)
    assert any(changed[c].tobytes() != expected[c].tobytes() for c in expected)
    entry = _apply_entry(ms)
    assert entry["weight_version"] == "rang_original" and entry["weights_written"]
    config = w2.write_config(work, STAGES, name="off.yaml")
    w2.cli("apply", config, ms, "--force")
    now = _weights(ms)
    for c in expected:  # WEIGHT_SPECTRUM added by the first run: spread back
        assert now[c].tobytes() == expected[c].tobytes(), c
    entry = _apply_entry(ms)
    assert entry["summary"]["weights_restored_before"] == "rang_original"
    saved = entry["weights_saved_before_restore"]
    assert saved.startswith("rang_rerun_")
    assert np.array_equal(weightversions.load(ms, saved, "WEIGHT"), changed["WEIGHT"])
    assert not entry["weights_written"]


def test_forced_apply_repeats_its_weights(fresh):
    ms, work = fresh("again", REWEIGHT)
    first = _weights(ms)
    config = work / "config.yaml"
    w2.cli("apply", config, ms, "--force")
    _same(_weights(ms), first)
    assert weightversions.versions(ms)[0] == "rang_original"


def test_a_rerun_that_found_the_weights_unchanged_saves_nothing(fresh):
    ms, work = fresh("nowrite", "")
    before = weightversions.versions(ms)
    w2.cli("apply", work / "config.yaml", ms, "--force")
    assert weightversions.versions(ms) == before
    assert _apply_entry(ms)["summary"]["weights_restored_before"] is None


def test_weights_changed_before_a_new_run_directory_get_their_own_version(fresh):
    ms, work = fresh("second", REWEIGHT)
    after_first = _weights(ms)
    archive = {
        c: weightversions.load(ms, "rang_original", c)
        for c in weightversions.columns(ms, "rang_original")
    }
    # A second run directory on the same MS: its apply starts from the
    # weights the first run left, not from rang_original.
    shutil.rmtree(core_pipeline.default_run_dir(ms))
    config = w2.write_config(work, STAGES + WRITE, name="second.yaml")
    w2.cli("run", config, ms)
    entry = _apply_entry(ms)
    own = entry["weight_version"]
    assert own.startswith("rang_apply_") and entry["weights_written"]
    for c in weightversions.columns(ms, own):
        assert np.array_equal(weightversions.load(ms, own, c), after_first[c]), c
    for c, v in archive.items():  # kept as it was
        assert np.array_equal(weightversions.load(ms, "rang_original", c), v), c
    config = w2.write_config(work, STAGES, name="off.yaml")
    w2.cli("apply", config, ms, "--force")
    _same(_weights(ms), after_first)
