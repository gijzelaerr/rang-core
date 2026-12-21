# SPDX-License-Identifier: MIT
"""A heavy-lock job's threads stay within its booked slots (issue #67).

DD16's snelkat solves used about 14 cores in a 6-slot hold: rayon, OpenMP and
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
    from snel import core_cli

    env = {}
    hl.cap_threads(env, 4)
    pinned = core_cli.pin_threads(env)
    assert set(pinned) >= {"OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"}
    assert env["OMP_NUM_THREADS"] == "1" and env["RAYON_NUM_THREADS"] == "4"
    explicit = {"OMP_NUM_THREADS": "4"}
    core_cli.pin_threads(explicit)
    assert explicit["OMP_NUM_THREADS"] == "4"


def test_check_pytest_workers_follow_the_hold():
    from snel import check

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


def test_snelkat_core_warns_on_threads_above_the_hold():
    from snel import core_pipeline

    config = {"image": {"threads": 16}, "data": {"threads": None}}
    assert core_pipeline.booking_warnings(config, {}) == []
    (w,) = core_pipeline.booking_warnings(config, {hl.HELD_VAR: "6:20"})
    assert w.startswith("image.threads: 16 exceeds") and "6 slots" in w
    assert core_pipeline.booking_warnings(config, {hl.HELD_VAR: "16:20"}) == []


CHILD = r"""
import json, os, sys, threading, time
import numpy as np
from snel import core


def thread_cpu():
    # {native thread id: CPU seconds} of this process's threads, or None.
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Entry(ctypes.Structure):  # THREADENTRY32
            _fields_ = [(n, wintypes.DWORD) for n in (
                "dwSize", "cntUsage", "th32ThreadID", "th32OwnerProcessID",
                "tpBasePri", "tpDeltaPri", "dwFlags")]

        k = ctypes.windll.kernel32
        k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        k.OpenThread.restype = wintypes.HANDLE
        snap = k.CreateToolhelp32Snapshot(0x4, 0)  # TH32CS_SNAPTHREAD
        e = Entry()
        e.dwSize = ctypes.sizeof(Entry)
        tids = []
        ok = k.Thread32First(wintypes.HANDLE(snap), ctypes.byref(e))
        while ok:
            if e.th32OwnerProcessID == os.getpid():
                tids.append(e.th32ThreadID)
            ok = k.Thread32Next(wintypes.HANDLE(snap), ctypes.byref(e))
        k.CloseHandle(wintypes.HANDLE(snap))
        out = {}
        for tid in tids:
            h = k.OpenThread(0x0800, False, tid)  # THREAD_QUERY_LIMITED_INFORMATION
            if not h:
                continue
            t = [wintypes.FILETIME() for _ in range(4)]
            if k.GetThreadTimes(wintypes.HANDLE(h), *(ctypes.byref(x) for x in t)):
                out[tid] = sum(
                    ((x.dwHighDateTime << 32) | x.dwLowDateTime) / 1e7 for x in t[2:]
                )
            k.CloseHandle(wintypes.HANDLE(h))
        return out
    task = "/proc/self/task"
    if not os.path.isdir(task):
        return None
    tick, out = os.sysconf("SC_CLK_TCK"), {}
    for tid in os.listdir(task):
        try:
            with open(f"{task}/{tid}/stat") as f:
                fields = f.read().rsplit(")", 1)[1].split()
            out[int(tid)] = (int(fields[11]) + int(fields[12])) / tick
        except (OSError, IndexError, ValueError):
            continue
    return out


rng = np.random.default_rng(67)
nrow, nchan, nsrc = 4000, 32, 40
uvw = rng.normal(0, 500, (nrow, 3))
freq = np.linspace(0.9e9, 1.6e9, nchan)
lm = rng.normal(0, 0.01, (nsrc, 2))
args = (uvw, freq, lm, np.zeros(nsrc), np.ones(nsrc), np.zeros((nsrc, 1)),
        np.zeros(nsrc, bool), np.full(nsrc, 1.3e9), np.zeros((nsrc, 3)))
main = threading.get_native_id()


def others_since(t0):
    # The other threads' CPU seconds since t0, largest first: the core's pool
    # (and any idle helper thread); the calling thread itself is left out.
    t1 = thread_cpu()
    if t0 is None or t1 is None:
        return None
    return sorted((t1[t] - t0.get(t, 0.0) for t in t1 if t != main), reverse=True)


core.predict_components(*args)  # the pool is built at first use
t0 = thread_cpu()
w0, c0, calls = time.perf_counter(), time.process_time(), 0
# 3 s, longer (to 30 s) while a second thread has done under 0.05 s or 2 %%
# of the work: on a loaded host the thread that runs takes the whole kernel
# while the other waits for a CPU (issue #444: with 4 busy processes on the
# job's 2 CPUs, 8 of 60 runs of 3 s gave the second thread 0 to 0.06 s).
while True:
    core.predict_components(*args)  # threads=0: the core's global pool
    calls += 1
    w = time.perf_counter() - w0
    if w >= 3.0 and calls %% 20 == 0:
        others = others_since(t0)
        if (w >= 30.0 or others is None or len(others) < 2
                or others[1] >= max(0.05, 0.02 * sum(others))):
            break
wall, cpu = time.perf_counter() - w0, time.process_time() - c0
others = others_since(t0)
print("RESULT " + json.dumps({
    "cores": cpu / wall, "calls": calls, "others": others, "wall": wall,
    "env": {k: os.environ.get(k) for k in %r},
}))
"""


def test_booked_job_measured_cores_within_slots(tmp_path):
    """A shared hold of 2 slots runs a rayon kernel at its default threads
    (the core's global pool, as snelkat's solves and GeMClean without -j): the
    measured cores, process CPU time over wall, stay at or below the slots,
    and the kernel's work is spread over exactly `slots` threads."""
    pytest.importorskip("snel._core")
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
    # Load only lowers CPU over wall, so the upper bound holds on any host.
    assert got["cores"] <= slots + 0.3
    # Not vacuous: the kernel ran in parallel on `slots` threads. Until
    # 2026-12-09 this was CPU over wall > 1.05, which a loaded host cannot give
    # (CI runners measured 0.90 to 1.02, issue #444) and so was skipped on CI.
    # Each thread's own CPU time does not depend on the host's share of
    # CPU given to the job, only its split does: the child runs until a
    # second thread has done that much. A thread is busy when it did at least
    # 0.05 s and 2 % of the other threads' CPU time; an idle BLAS or helper
    # thread reads 0, a pool of 1 leaves one busy thread, a pool of 4 four.
    others = got["others"]
    if others is None:
        pytest.skip("no per-thread CPU times on this platform")
    busy = [s for s in others if s >= max(0.05, 0.02 * sum(others))]
    assert len(busy) == slots, others
