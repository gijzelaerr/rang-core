# SPDX-License-Identifier: MIT
"""Selfcal SHA-256 scheduling, issue #637."""

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from types import SimpleNamespace

import numpy as np
import pytest
from snel import (
    cal_selfcal,
    core_cli,
    core_pipeline,
    core_tasks,
    core_writeback,
    rusage,
)
from test_p9_selfcal_model import c5, sky


def test_hash_order_and_thread_budget(monkeypatch):
    # The first file finishes second. Exercise the queue boundary too.
    monkeypatch.setenv("RAYON_NUM_THREADS", "2")
    second = threading.Event()

    def read(i):
        if i == 0:
            assert second.wait(10)
        if i == 1:
            second.set()
        return i

    files = list(range(257))
    assert list(core_tasks.map_file_hashes(read, files)) == files

    def thread(_):
        return threading.current_thread()

    here = threading.current_thread()
    assert list(core_tasks.map_file_hashes(thread, files, 1)) == [here] * len(files)
    monkeypatch.setenv("RAYON_NUM_THREADS", "1")
    assert list(core_tasks.map_file_hashes(thread, files)) == [here] * len(files)


def test_selfcal_config_limits_image_and_receipt_hashing(tmp_path, monkeypatch):
    monkeypatch.setenv("RAYON_NUM_THREADS", "16")
    pools = []

    def pool(max_workers):
        pools.append(max_workers)
        return ThreadPoolExecutor(max_workers)

    def image(binary, argv, log):
        log.write_text("done")
        for name in ("a", "b", "c"):
            (log.parent / name).write_bytes(name.encode())
        return 0.0

    def execute(config, path, ms, stages, *, run_dir, **kwargs):
        ctx = {"config": config, "ms": ms, "info": {"fields": ["TGT"]}}
        core_pipeline._selfcal_image(
            ctx, SimpleNamespace(argv=[]), "DATA", 0, run_dir, 1
        )

    monkeypatch.setattr("concurrent.futures.ThreadPoolExecutor", pool)
    monkeypatch.setattr(core_pipeline, "execute", execute)
    monkeypatch.setattr(core_pipeline, "run_gemclean", image)

    def digest(data, image):
        config = tmp_path / "config.yaml"
        config.write_text(
            f"version: 1\ndata: {{threads: {data}}}\n"
            f"image: {{size: 32, scale: 2asec, threads: {image}}}\n"
        )
        run = tmp_path / f"run-{data}-{image}"
        receipt = tmp_path / "receipt.json"
        pools.clear()
        core_cli.dispatch(
            [
                "--receipt",
                str(receipt),
                "selfcal",
                str(config),
                str(tmp_path / "x.ms"),
                "--run-dir",
                str(run),
            ]
        )
        (output,) = json.loads(receipt.read_bytes())["outputs"]
        return output["tree_sha256"]

    expected = digest("null", "null")
    assert pools == [3, 4]  # The log is only hashed in the receipt.
    for limits in (("null", 1), (1, "null"), (1, 4), (4, 1)):
        assert digest(*limits) == expected
        assert pools == []
    assert digest(4, 2) == expected
    assert pools == [2, 2]


def test_disappearing_entry_and_io_failure(tmp_path, monkeypatch):
    monkeypatch.setenv("RAYON_NUM_THREADS", "2")
    for name in ("a", "b", "c"):
        (tmp_path / name).write_bytes(name.encode())
    original = core_cli._file_entry

    def read(path, content):
        if path.name == "b":
            raise FileNotFoundError(path)
        return original(path, content)

    monkeypatch.setattr(core_cli, "_file_entry", read)
    expected = core_cli._path_record(tmp_path, True)
    assert expected["files"] == expected["bytes"] == 2
    entries = b"".join(k + sha256(k).hexdigest().encode() for k in (b"a", b"c"))
    assert expected["tree_sha256"] == sha256(entries).hexdigest()
    assert core_cli._path_record(tmp_path, True, threads=2) == expected

    def fail(path, content):
        raise OSError(f"failed on {path.name}")

    monkeypatch.setattr(core_cli, "_file_entry", fail)
    with pytest.raises(OSError, match="failed on a"):
        core_cli._path_record(tmp_path, True, threads=2)


@pytest.mark.skipif(
    not c5.core_ms_write.has_creator(),
    reason="extension built without the table writer",
)
def test_selfcal_files_and_receipt_bytes(tmp_path, monkeypatch):
    ms, _, bins = c5.make_ms(tmp_path / "x.ms", "delay", noise=0.05)
    run = tmp_path / "run"
    receipt = core_cli.Receipt(["snel", "selfcal"], "selfcal", None, [ms, run], [])
    run.mkdir()
    sky(run / "image", c5.CENTRE, channels=3)
    files = sorted(run.glob("*.fits"))
    sol = cal_selfcal.solve(
        ms,
        {"name": "S", "type": "Sd", "solint": 3},
        rows=np.arange(len(bins)),
        field_id=0,
        input_column="DATA",
        model_column="MODEL_TRUE",
        weight_column="WEIGHT",
    )
    cal_selfcal.to_store(sol, run / "gains.qc", [f"m{a:03d}" for a in range(c5.NANT)])
    with core_writeback.WriteBack(ms, stage="test") as w:
        cal_selfcal.apply(w, sol, input_column="DATA", output_column="CORRECTED_DATA")

    def snapshot():
        return {
            p.relative_to(tmp_path): p.read_bytes()
            for p in tmp_path.rglob("*")
            if p.is_file()
        }

    # Compare the two schedules on the same files and the same clock and
    # resource readings. The receipt includes their values and the MS mtimes.
    monkeypatch.setattr(core_cli.time, "perf_counter", lambda: receipt.clock + 2)
    monkeypatch.setattr(rusage, "cpu_seconds", lambda: 3.0)
    monkeypatch.setattr(rusage, "peak_rss_mb", lambda: 10.0)
    original = snapshot()
    expected = {p.name: sha256(p.read_bytes()).hexdigest() for p in files}

    def write(workers):
        monkeypatch.setattr(core_tasks, "total_threads", lambda: workers)
        digests = core_pipeline._selfcal_hashes(files, None)
        assert list(digests.items()) == list(expected.items())
        core_pipeline._write_json(run / "summary.json", {"files": digests})
        receipt.write(tmp_path / "receipt.json", 0)
        return snapshot()

    serial = write(1)
    assert all(serial[k] == v for k, v in original.items())
    assert write(4) == serial
