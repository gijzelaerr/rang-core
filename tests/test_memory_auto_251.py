"""Issue #251: `data.memory_limit_gb: auto`, the smallest of the heavy-lock
booking, the cgroup limit, the Slurm job's memory and 80 % of the memory
available; numbers unchanged; chunking (and so results) do not depend on it."""

import numpy as np
import pytest
from rang import core_chunks, core_config, core_pipeline
from test_w2_commands import cli, column, make_ms, pytestmark, write_config  # noqa: F401

GIB = 1 << 30


def test_auto_takes_the_smallest_source():
    auto = core_chunks.auto_limit
    assert auto({}, cgroup=0, available=0) == (
        8.0,
        "the default (no booking, job or host memory found)",
    )
    assert auto({}, cgroup=0, available=100 * GIB) == (
        80.0,
        "80 % of the memory available",
    )
    gb, why = auto({"RANG_HEAVY_LOCK_HELD": "8:24"}, cgroup=0, available=100 * GIB)
    assert (gb, why) == (24.0, "the heavy-lock booking (RANG_HEAVY_LOCK_HELD)")
    gb, why = auto({"RANG_HEAVY_LOCK_HELD": "8:24"}, cgroup=16 * GIB, available=0)
    assert (gb, why) == (16.0, "the cgroup memory limit")
    gb, why = auto({"SLURM_MEM_PER_NODE": "12288"}, cgroup=0, available=100 * GIB)
    assert (gb, why) == (12.0, "the Slurm job (SLURM_MEM_PER_NODE)")
    env = {"SLURM_MEM_PER_CPU": "2048", "SLURM_CPUS_ON_NODE": "4"}
    assert auto(env, cgroup=0, available=100 * GIB)[0] == 8.0
    # rounded down to 0.1 GiB, never below 0.5
    assert auto({}, cgroup=int(3.27 * GIB), available=0)[0] == 3.2
    assert auto({}, cgroup=1 << 20, available=0)[0] == 0.5


def test_the_config_takes_auto_and_numbers_as_before():
    def data(value):
        config, errors = core_config.resolve(
            {"version": 1, "data": {"memory_limit_gb": value}}
        )
        return config["data"]["memory_limit_gb"], errors

    assert data("auto") == ("auto", [])
    assert data(12) == (12.0, [])
    assert data("lots")[1] and data(0)[1]
    assert core_chunks.limit_gb({"memory_limit_gb": 12.0}) == 12.0
    assert core_chunks.limit_gb({"memory_limit_gb": None}) == 8.0


def test_a_run_with_auto_equals_one_with_the_number(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(core_chunks, "_auto_limit_once", lambda: (3.0, "a test"))
    a, b = make_ms(tmp_path / "a.ms"), make_ms(tmp_path / "b.ms")
    stages = "run: {stages: [flag, calibrate, apply]}\n"
    auto = write_config(tmp_path, stages + "data: {memory_limit_gb: auto}\n", "a.yaml")
    fixed = write_config(tmp_path, stages + "data: {memory_limit_gb: 3}\n", "b.yaml")
    cli("--no-receipt", "run", auto, a)
    assert "data.memory_limit_gb auto: 3 GiB, from a test" in capsys.readouterr().err
    cli("--no-receipt", "run", fixed, b)
    for name in ("FLAG", "CORRECTED_DATA"):
        assert np.array_equal(column(a, name), column(b, name), equal_nan=True)
    # a resource key: auto does not change the stage hash
    ca = core_config.validate_file(auto, ["flag"])
    cb = core_config.validate_file(fixed, ["flag"])
    assert core_config.stage_hash(ca, "calibrate") == core_config.stage_hash(
        cb, "calibrate"
    )


@pytest.mark.parametrize("held", ["", "x", "4:"])
def test_a_bad_booking_is_ignored(held):
    gb, _ = core_chunks.auto_limit(
        {"RANG_HEAVY_LOCK_HELD": held}, cgroup=0, available=10 * GIB
    )
    assert gb == 8.0
    assert core_pipeline.booking_warnings({"data": {}}, {}) == []
