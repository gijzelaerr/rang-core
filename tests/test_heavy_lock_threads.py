# SPDX-License-Identifier: MIT
"""A heavy-lock job's threads stay within its booked slots (issue #67).

DD16's rang solves used about 14 cores in a 6-slot hold: rayon, OpenMP and
BLAS sized their pools by the host's cores. `heavy_lock.py run` now exports
the thread variables at the booking (research/lock-threads.md).
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "tools" / "heavy_lock.py"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


hl = _load("heavy_lock")
VARS = hl.THREAD_VARS


def _clean_env(**extra) -> dict:
    """This process's environment without any hold, lock or thread setting
    (the test itself runs inside a hold)."""
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in VARS
        and k not in (hl.HELD_VAR, hl.PID_VAR, hl.THREADS_SET_VAR, "RANG_HEAVY_LOCK")
    }
    env.update(extra)
    return env


def test_cap_threads_sets_unset_and_keeps_explicit():
    env = {"OMP_NUM_THREADS": "3", "MKL_NUM_THREADS": ""}
    names = hl.cap_threads(env, 2)
    assert names == ["RAYON_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"]
    assert env["OMP_NUM_THREADS"] == "3"  # the command's own setting wins
    assert env["RAYON_NUM_THREADS"] == env["OPENBLAS_NUM_THREADS"] == "2"
    assert hl.lock_set(env) == {n: "2" for n in names}


def test_cap_threads_replaces_an_outer_locks_values_only():
    env = {}
    hl.cap_threads(env, 8)
    env["OMP_NUM_THREADS"] = "5"  # changed by hand inside the outer hold
    hl.cap_threads(env, 2)
    assert env["RAYON_NUM_THREADS"] == "2" and env["OMP_NUM_THREADS"] == "5"
    assert "OMP_NUM_THREADS" not in hl.lock_set(env)


def test_child_env_shared_and_exclusive(monkeypatch):
    for v in (*VARS, hl.THREADS_SET_VAR):
        monkeypatch.delenv(v, raising=False)
    env = hl._child_env(3, 4.0)
    assert all(env[v] == "3" for v in VARS)
    assert env[hl.HELD_VAR] == "3:4"
    env = hl._child_env(hl.CAPACITY_SLOTS, 48.0, hl.exclusive_threads())
    assert env["RAYON_NUM_THREADS"] == str(hl.exclusive_threads())
    assert hl.exclusive_threads() <= min(hl.CAPACITY_SLOTS, os.cpu_count() or 1)
    if sys.platform == "win32":
        names = env["WSLENV"].split(":")
        assert hl.PID_VAR in names and hl.THREADS_SET_VAR in names
        assert all(v in names for v in VARS)


def test_child_env_passes_only_lock_set_names_to_wsl(monkeypatch):
    monkeypatch.setattr(hl.sys, "platform", "win32")
    monkeypatch.setenv("OMP_NUM_THREADS", "1")
    monkeypatch.setenv("WSLENV", "FOO/u")
    for v in ("RAYON_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.delenv(hl.THREADS_SET_VAR, raising=False)
    names = hl._child_env(2, 1.0)["WSLENV"].split(":")
    assert names[0] == "FOO/u" and "OMP_NUM_THREADS" not in names
    assert "RAYON_NUM_THREADS" in names and hl.THREADS_SET_VAR in names


def test_over_booking_detection():
    env = {"RAYON_NUM_THREADS": "16", "OMP_NUM_THREADS": "1"}
    cmd = ["gemclean", "-j", "16", "-jx", "-j8", "image.threads=12", "--threads=3"]
    found = hl.over_booking(cmd, 4, env)
    assert found == ["RAYON_NUM_THREADS=16", "-j 16", "-j8", "image.threads=12"]
    # values the lock itself exported are never "over"
    env = {}
    hl.cap_threads(env, 16)
    assert hl.over_booking(["x", "data.threads=2"], 4, env) == []


def test_status_marks_cpu_over():
    assert hl.cpu_over(6, 14.0) and not hl.cpu_over(6, 7.0)
    assert not hl.cpu_over(6, None) and not hl.cpu_over(0, 3.0)
    assert "CPU OVER" in hl.use_note(6, 14.0)
    assert "CPU OVER" not in hl.use_note(6, 5.9)
    hold = {
        "slots": 6,
        "lend": True,
        "_cpu": {"tree_peak": 14.2, "tree_covered_s": 120.0, "blind": None},
    }
    assert hl.sustained_over(hold) and "CPU OVER" in hl.lend_note(hold)
    hold["_cpu"] = {"tree_peak": 14.2, "tree_covered_s": 120.0, "blind": "wsl.exe"}
    assert "CPU OVER" in hl.lend_note(hold)
    hold["_cpu"] = {"tree_peak": 5.0, "tree_covered_s": 120.0, "blind": None}
    assert not hl.sustained_over(hold) and "CPU OVER" not in hl.lend_note(hold)


def test_cli_caps_stay_under_the_lock(monkeypatch):
    from rang import core_cli

    env = {}
    hl.cap_threads(env, 4)
    pinned = core_cli.pin_threads(env)
    assert set(pinned) >= {"OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"}
    assert env["OMP_NUM_THREADS"] == "1" and env["RAYON_NUM_THREADS"] == "4"
    explicit = {"OMP_NUM_THREADS": "4"}
    core_cli.pin_threads(explicit)
    assert explicit["OMP_NUM_THREADS"] == "4"


def test_check_pytest_workers_follow_the_hold():
    from rang import check

    assert check.pytest_workers({}) == check.PYTEST_WORKERS
    assert check.pytest_workers({hl.HELD_VAR: "2:4"}) == min(2, check.PYTEST_WORKERS)
    env = {hl.HELD_VAR: "8:12"}
    hl.cap_threads(env, 8)
    extra = check.pytest_env(4, env)
    assert extra["RAYON_NUM_THREADS"] == "2"
    merged = {**env, **extra}
    assert hl.lock_set(merged)["RAYON_NUM_THREADS"] == "2"
    assert check.pytest_env(4, {**env, "RAYON_NUM_THREADS": "3"}) == {}
    assert check.pytest_env(4, {"RAYON_NUM_THREADS": "8"}) == {}


def test_rang_core_warns_on_threads_above_the_hold():
    from rang import core_pipeline

    config = {"image": {"threads": 16}, "data": {"threads": None}}
    assert core_pipeline.booking_warnings(config, {}) == []
    (w,) = core_pipeline.booking_warnings(config, {hl.HELD_VAR: "6:20"})
    assert w.startswith("image.threads: 16 exceeds") and "6 slots" in w
    assert core_pipeline.booking_warnings(config, {hl.HELD_VAR: "16:20"}) == []


CHILD = r"""
import json, os, time
import numpy as np
from rang import core

rng = np.random.default_rng(67)
nrow, nchan, nsrc = 4000, 32, 40
uvw = rng.normal(0, 500, (nrow, 3))
freq = np.linspace(0.9e9, 1.6e9, nchan)
lm = rng.normal(0, 0.01, (nsrc, 2))
args = (uvw, freq, lm, np.zeros(nsrc), np.ones(nsrc), np.zeros((nsrc, 1)),
        np.zeros(nsrc, bool), np.full(nsrc, 1.3e9), np.zeros((nsrc, 3)))
core.predict_components(*args)  # the pool is built at first use
w0, c0, calls = time.perf_counter(), time.process_time(), 0
while time.perf_counter() - w0 < 3.0:
    core.predict_components(*args)  # threads=0: the core's global pool
    calls += 1
wall, cpu = time.perf_counter() - w0, time.process_time() - c0
print("RESULT " + json.dumps({
    "cores": cpu / wall, "calls": calls,
    "env": {k: os.environ.get(k) for k in %r},
}))
"""


def test_booked_job_measured_cores_within_slots(tmp_path):
    """A shared hold of 2 slots runs a rayon kernel at its default threads
    (the core's global pool, as rang's solves and GeMClean without -j): the
    measured cores, process CPU time over wall, stay at or below the slots."""
    pytest.importorskip("rang._core")
    slots = 2
    child = tmp_path / "child.py"
    child.write_text(CHILD % (VARS,), encoding="utf-8")
    env = _clean_env(RANG_HEAVY_LOCK=str(tmp_path / "heavy"))
    out = subprocess.run(
        [sys.executable, str(HELPER), "run", "--slots", str(slots), "--mem", "1",
         "--poll", "0.05", "--", sys.executable, str(child)],
        env=env, capture_output=True, text=True, timeout=300, check=False,
    )  # fmt: skip
    assert out.returncode == 0, out.stderr
    line = next(x for x in out.stdout.splitlines() if x.startswith("RESULT "))
    got = json.loads(line[len("RESULT ") :])
    assert got["env"] == {v: str(slots) for v in VARS}
    print(f"measured {got['cores']:.2f} cores at {slots} slots, {got['calls']} calls")
    assert got["cores"] <= slots + 0.3
    # The lower bound only where the host is ours: hosted CI runners are shared and
    # measured 0.90 to 1.02 cores for an unchanged kernel (2026-12-02 and -03).
    if (os.cpu_count() or 1) >= 2 * slots and not os.environ.get("CI"):
        assert got["cores"] > 1.05  # the kernel ran in parallel: not vacuous
