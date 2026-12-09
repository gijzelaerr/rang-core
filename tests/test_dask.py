# SPDX-License-Identifier: MIT
"""The Dask executor (research/multinode-4.md): flag, calibrate and apply
through Dask workers equal the inline path, from a cluster the executor
starts and from a scheduler address; a failed task raises in plan order; a
worker of another build is refused; the keys are validated and leave the
stage hash alone; the Slurm and PBS worker job scripts are what
dask-jobqueue writes for them, and a real SLURMCluster where Slurm answers
(CI's one-node Slurm); the kernels a
chunk task runs release the GIL. The comparisons on the public fixture and
on w3.ms are `tools/oracles/multinode/run.py` (arms Dk*)."""

import importlib.util
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest
from rang import core_config, core_dask, core_tasks

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "test_spool_for_dask", ROOT / "tests" / "test_spool.py"
)
sp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sp)
cta, w2, w3, needs_writer = sp.cta, sp.w2, sp.w3, sp.needs_writer
_flag_specs = sp._flag_specs

needs_dask = pytest.mark.skipif(
    importlib.util.find_spec("distributed") is None,
    reason="distributed not installed (pip install 'rang-core[dask]')",
)
needs_jobqueue = pytest.mark.skipif(
    importlib.util.find_spec("dask_jobqueue") is None,
    reason="dask-jobqueue not installed",
)


# -- keys ---------------------------------------------------------------------------


def test_the_dask_keys_are_resource_keys_and_validated():
    a, _ = core_config.resolve({"version": 1})
    b, errors = core_config.resolve(
        {
            "version": 1,
            "data": {
                "executor": "dask",
                "dask_address": "tcp://10.0.0.1:8786",
                "dask_wait_s": 30,
                "processes": 8,
            },
        }
    )
    assert errors == []
    for stage in core_config.STAGES:
        assert core_config.stage_hash(a, stage) == core_config.stage_hash(b, stage)
    opts = core_dask.options(b)
    assert opts["address"] == "tcp://10.0.0.1:8786"
    assert opts["wait_s"] == 30.0
    _, errors = core_config.resolve(
        {
            "version": 1,
            "data": {
                "executor": "dask",
                "dask_cluster": "slurm",
                "dask_wait_s": 0,
                "dask_memory_gb": -1,
            },
        }
    )
    assert {p for p, _ in errors} == {
        "data.dask_wait_s",
        "data.dask_memory_gb",
        "data.dask_threads",
    }
    _, errors = core_config.resolve(
        {"version": 1, "data": {"executor": "dask", "dask_cluster": "sge"}}
    )
    assert [p for p, _ in errors] == ["data.dask_cluster"]


def test_the_executor_shares_threads_among_local_dask_workers():
    ex = core_tasks.Executor(4, 16, kind="dask", dask=core_dask.options({}))
    assert ex.threads_per_process == 4
    opts = dict(core_dask.options({}), threads=3)
    assert core_tasks.Executor(4, 16, kind="dask", dask=opts).threads_per_process == 3
    opts = dict(core_dask.options({}), address="tcp://x:1")
    assert (
        core_tasks.Executor(4, 16, kind="dask", dask=opts).threads_per_process is None
    )


def test_a_worker_of_another_build_refuses_its_task():
    spec = core_tasks.ChunkSpec("flag", "flag-block", 0, "/no/such.ms")
    other = dict(core_dask._build(), core_sha256="0" * 64)
    with pytest.raises(core_dask.DaskError, match="build mismatch"):
        core_dask.run_task(spec, other)


# -- the Slurm and PBS job scripts (dask-jobqueue; no cluster runs here) ------------


def _hpc(cluster, **data):
    raw = {
        "version": 1,
        "data": {
            "executor": "dask",
            "dask_cluster": cluster,
            "dask_threads": 8,
            "processes": 4,
            "memory_limit_gb": 64,
            "dask_walltime": "06:00:00",
            "dask_queue": "Main",
            "dask_account": "b42",
            "dask_prologue": [
                "module load python",
                "source /scratch/me/venv/bin/activate",
            ],
            **data,
        },
    }
    config, errors = core_config.resolve(raw)
    assert errors == []
    return config


@needs_jobqueue
def test_the_slurm_worker_job_script():
    config = _hpc("slurm", dask_directives=["--exclusive"])
    text = core_dask.job_script(
        config, "tcp://10.1.2.3:8786", "/scratch/me/venv/bin/python"
    )
    lines = text.splitlines()
    for want in (
        "#SBATCH -J rang-worker",
        "#SBATCH -p Main",
        "#SBATCH -A b42",
        "#SBATCH -n 1",
        "#SBATCH --cpus-per-task=8",
        "#SBATCH --mem=18G",  # 64 / 4 + 2
        "#SBATCH -t 06:00:00",
        "#SBATCH --exclusive",
        "export RAYON_NUM_THREADS=8",
        "export DASK_DISTRIBUTED__WORKER__MEMORY__TERMINATE=False",
        "module load python",
        "source /scratch/me/venv/bin/activate",
    ):
        assert want in lines, want
    worker = lines[-1]
    assert worker.startswith(
        "/scratch/me/venv/bin/python -m distributed.cli.dask_worker"
    )
    assert "tcp://10.1.2.3:8786" in worker
    assert "--nthreads 1" in worker
    # The prologue runs before the worker.
    assert lines.index("export RAYON_NUM_THREADS=8") < len(lines) - 1


@needs_jobqueue
def test_the_pbs_worker_job_script():
    config = _hpc("pbs", dask_memory_gb=24, dask_directives=["-l place=excl"])
    text = core_dask.job_script(config, "tcp://10.1.2.3:8786", "/opt/py")
    lines = text.splitlines()
    for want in (
        "#PBS -N rang-worker",
        "#PBS -q Main",
        "#PBS -A b42",
        "#PBS -l select=1:ncpus=8:mem=24GB",
        "#PBS -l walltime=06:00:00",
        "#PBS -l place=excl",
        "export RAYON_NUM_THREADS=8",
    ):
        assert want in lines, want
    assert "--nthreads 1" in lines[-1]
    assert lines[-1].startswith(
        "/opt/py -m distributed.cli.dask_worker tcp://10.1.2.3:8786"
    )


@needs_jobqueue
def test_the_dask_script_command(tmp_path, capsys):
    config = tmp_path / "c.yaml"
    config.write_text(
        "version: 1\ndata: {executor: dask, dask_cluster: slurm, dask_threads: 4}\n"
    )
    assert core_dask.main(["script", str(config), "--python", "/opt/py"]) == 0
    out = capsys.readouterr().out
    assert "#SBATCH --cpus-per-task=4" in out
    assert "#SBATCH --mem=10G" in out  # 8 / 1 + 2
    config.write_text("version: 1\ndata: {executor: dask}\n")
    assert core_dask.main(["script", str(config)]) == 2


# -- the executor -------------------------------------------------------------------


@needs_dask
@needs_writer
def test_flag_tasks_through_a_local_dask_cluster_equal_inline(tmp_path):
    specs = _flag_specs(tmp_path)
    assert len(specs) > 4
    inline = list(core_tasks.INLINE.map(specs, None))
    ex = core_tasks.Executor(2, 2, kind="dask", dask=core_dask.options({}))
    try:
        got = list(ex.map(specs, None))
        record = ex.describe()
    finally:
        ex.close()
    assert len(got) == len(inline)
    for a, b in zip(inline, got):
        assert a["flag"].tobytes() == b["flag"].tobytes()
        assert (a["before"], a["after"]) == (b["before"], b["after"])
    assert record["executor"] == "dask"
    assert record["dask_workers"] == 2
    assert record["dask_threads_per_worker"] == [1]
    assert record["rayon_threads_per_worker"] == ["1"]
    assert record["dask_tasks"] == {"submitted": len(specs)}


@needs_dask
@needs_writer
def test_a_failed_dask_task_raises_in_plan_order(tmp_path):
    specs = _flag_specs(tmp_path)
    specs[3].params["column"] = "NO_SUCH_COLUMN"
    inline = list(core_tasks.INLINE.map(specs[:3], None))
    got = []
    ex = core_tasks.Executor(2, 2, kind="dask", dask=core_dask.options({}))
    try:
        with pytest.raises(Exception, match="NO_SUCH_COLUMN"):
            got.extend(ex.map(specs, None))
    finally:
        ex.close()
    assert len(got) == 3
    for a, b in zip(inline, got):
        assert a["flag"].tobytes() == b["flag"].tobytes()


@needs_dask
@needs_writer
def test_flag_tasks_through_a_scheduler_address(tmp_path):
    from distributed import LocalCluster

    specs = _flag_specs(tmp_path)
    inline = list(core_tasks.INLINE.map(specs, None))
    with LocalCluster(
        n_workers=2,
        threads_per_worker=1,
        processes=True,
        host="127.0.0.1",
        dashboard_address=None,
        env={"RAYON_NUM_THREADS": "1"},
    ) as cluster:
        opts = dict(core_dask.options({}), address=cluster.scheduler_address)
        ex = core_tasks.Executor(2, kind="dask", dask=opts)
        try:
            got = list(ex.map(specs, None))
            record = ex.describe()
        finally:
            ex.close()
    for a, b in zip(inline, got):
        assert a["flag"].tobytes() == b["flag"].tobytes()
    assert record["dask_address"] == opts["address"]
    assert record["dask_cluster"] is None


def _stages_against_one_process(tmp_path, dask_data):
    """flag, calibrate and apply with `data: {executor: dask, ...}` against
    one process; returns the Dask arm's `chunking` records."""
    out = {}
    for arm in ("one", "dask"):
        work = tmp_path / arm
        work.mkdir()
        ms = w2.make_ms(work / "x.ms")
        data = f"data: {{executor: dask, {dask_data}}}\n" if arm == "dask" else ""
        config = w3._config(work, w3.CONFIG, data)
        out[arm] = cta._run(
            work,
            ms,
            config,
            ("flag", "calibrate", "apply"),
            ("FLAG", "MODEL_DATA", "CORRECTED_DATA"),
        )
    cta._equal(out["one"], out["dask"])
    chunking = out["dask"]["chunking"]
    assert all(chunking[s]["executor"] == "dask" for s in chunking)
    return chunking


@needs_dask
@needs_writer
def test_the_stages_through_dask_workers_equal_one_process(tmp_path):
    chunking = _stages_against_one_process(
        tmp_path, "processes: 2, threads: 2, chunk_rows: 7, dask_wait_s: 120"
    )
    assert max(p["chunks"] for p in chunking["calibrate"]["partitions"]) > 1
    assert max(chunking["flag"]["blocks"]) > 1
    assert chunking["flag"]["dask_workers"] == 2


def _slurm_idle():
    if not (shutil.which("sbatch") and shutil.which("sinfo")):
        return False
    try:
        out = subprocess.run(
            ["sinfo", "-h", "-o", "%T"],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return any(s.strip().startswith(("idle", "mix")) for s in out.splitlines())


@needs_dask
@needs_jobqueue
@needs_writer
@pytest.mark.skipif(
    os.name != "posix" or not _slurm_idle(), reason="no Slurm cluster answers here"
)
def test_slurm_dask_workers_equal_one_process(tmp_path, monkeypatch):
    """dask-jobqueue's SLURMCluster for real: CI's one-node Slurm runs the
    worker jobs (research/multinode-4.md)."""
    monkeypatch.chdir(tmp_path)  # the jobs' slurm-*.out
    chunking = _stages_against_one_process(
        tmp_path,
        "processes: 2, chunk_rows: 7, dask_cluster: slurm, dask_threads: 1, "
        "dask_memory_gb: 1, dask_walltime: '00:20:00', dask_wait_s: 300",
    )
    assert chunking["flag"]["dask_cluster"] == "slurm"
    assert chunking["flag"]["dask_threads_per_worker"] == [1]


# -- the GIL ------------------------------------------------------------------------


def _ticks_inside(call, want=3, cap_s=5.0):
    """(ticks another Python thread took in the middle half of `call`'s runs,
    runs): `call` repeats until `want` such ticks or `cap_s` seconds.

    Counts, not wall time (issue #444: the longest gap between ticks, the
    earlier measure, grew with runner load and with Windows' 15.6 ms sleep
    steps, and a repeated call let ticks in between calls). The switch
    interval is raised for the measurement, so this thread gives up the GIL
    only where it releases it itself: a call that holds the GIL in C lets no
    tick in at any host load. The outer quarters of each run are left out
    too, where the call's own Python lines run. A released GIL gives ticks
    unless the ticker gets no CPU at all, so the call repeats rather than
    failing on a starved run."""
    ticks: list[float] = []
    done = threading.Event()

    def ticker():
        while not done.is_set():
            ticks.append(time.perf_counter())
            time.sleep(0.0005)

    t = threading.Thread(target=ticker)
    interval = sys.getswitchinterval()
    sys.setswitchinterval(30.0)
    t.start()
    time.sleep(0.02)
    spans, inside = [], 0
    try:
        end = time.perf_counter() + cap_s
        while inside < want and time.perf_counter() < end:
            s = time.perf_counter()
            call()
            e = time.perf_counter()
            q = (e - s) / 4
            spans.append((s, e))
            inside += sum(s + q < x < e - q for x in ticks[-10_000:])
    finally:
        done.set()
        t.join()
        sys.setswitchinterval(interval)
    return inside, len(spans)


def _rotate_call():
    from rang import cal_pol

    rng = np.random.default_rng(1)
    nrow, nchan = 60_000, 64
    data = (rng.standard_normal((nrow, nchan, 4)) + 0j).astype(np.complex64)
    p = rng.uniform(-1, 1, nrow)
    q = rng.uniform(-1, 1, nrow)
    return lambda: cal_pol.rotate(data, p, q)


def test_the_polarisation_kernels_release_the_gil():
    """cal_parang_rotate ran with the GIL held before this branch; with it
    released, another thread keeps ticking while it runs."""
    inside, runs = _ticks_inside(_rotate_call())
    assert inside >= 3, (inside, runs)


def test_a_call_that_holds_the_gil_shows_no_ticks():
    """The control of the test above: `sorted` on a list of ints stays in C
    with the GIL held, and no tick lands inside it."""
    if not getattr(sys, "_is_gil_enabled", lambda: True)():
        pytest.skip("free-threaded Python: no GIL to hold")
    values = np.random.default_rng(2).permutation(400_000).tolist()
    inside, runs = _ticks_inside(lambda: sorted(values), cap_s=1.0)
    assert inside == 0 and runs >= 2, (inside, runs)
