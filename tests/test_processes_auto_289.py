"""Issue #289: `data.processes: auto`, the booked or job cores over four
threads per process, at most one process per 2 GiB of the memory limit;
results do not depend on it (the chunk-task contract)."""

import numpy as np
from rang import core_chunks, core_config
from test_w2_commands import cli, column, make_ms, pytestmark, write_config  # noqa: F401


def _config(**data):
    config, errors = core_config.resolve({"version": 1, "data": data})
    assert errors == []
    return config


def test_booked_cores_take_the_booking_first():
    cores = core_chunks.booked_cores
    assert cores({"RANG_HEAVY_LOCK_HELD": "12:40", "SLURM_CPUS_PER_TASK": "8"})[0] == 12
    assert cores({"SLURM_CPUS_PER_TASK": "8", "NCPUS": "4"}) == (
        8,
        "the Slurm task (SLURM_CPUS_PER_TASK)",
    )
    assert cores({"NCPUS": "4"})[0] == 4
    assert cores({"RAYON_NUM_THREADS": "6"})[0] == 6
    assert cores({"RAYON_NUM_THREADS": "x"})[0] >= 1


def test_auto_divides_cores_and_memory(monkeypatch):
    monkeypatch.setattr(core_chunks, "booked_cores", lambda environ=None: (32, "test"))
    auto = core_chunks.auto_processes
    assert auto(_config(processes="auto", memory_limit_gb=64))[0] == 8
    assert auto(_config(processes="auto", memory_limit_gb=8))[0] == 4  # memory
    assert auto(_config(processes="auto", memory_limit_gb=1))[0] == 1
    assert auto(_config(processes="auto", threads=6, memory_limit_gb=64))[0] == 1
    config = _config(processes="auto", memory_limit_gb=64)
    config["flag"]["residual"]["mode"] = "flag"
    assert auto(config) == (1, "flag.residual is on (data.processes 1 only)")
    assert core_chunks.processes_of(_config(processes=3)) == 3


def test_auto_is_for_the_local_executor():
    _, errors = core_config.resolve(
        {"version": 1, "data": {"processes": "auto", "executor": "spool", "spool": "s"}}
    )
    assert (
        "data.processes",
        "auto is for executor local; give spool and dask the number of workers",
    ) in errors
    _, errors = core_config.resolve({"version": 1, "data": {"processes": "many"}})
    assert any(p == "data.processes" for p, _ in errors)


def test_a_run_with_auto_equals_one_process(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(core_chunks, "booked_cores", lambda environ=None: (8, "test"))
    a, b = make_ms(tmp_path / "a.ms"), make_ms(tmp_path / "b.ms")
    stages = "run: {stages: [flag, calibrate, apply]}\n"
    auto = write_config(
        tmp_path, stages + "data: {processes: auto, chunk_rows: 64}\n", name="a.yaml"
    )
    one = write_config(tmp_path, stages + "data: {chunk_rows: 64}\n", name="b.yaml")
    cli("--no-receipt", "run", auto, a)
    assert "data.processes auto: 2 (8 cores from test" in capsys.readouterr().err
    cli("--no-receipt", "run", one, b)
    for name in ("FLAG", "CORRECTED_DATA"):
        assert np.array_equal(column(a, name), column(b, name), equal_nan=True)
