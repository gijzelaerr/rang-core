# SPDX-License-Identifier: MIT
"""tools/heavy_lock.py: liveness on Windows and a read-only ``status``.

On Windows ``OpenProcess`` fails with ERROR_ACCESS_DENIED for a live process
of another user or an elevated one; ``pid_alive`` read that as dead, and
``status``, which swept dead tickets and holds, then removed live ones (found
2026-12-09 from a restricted token). Every test uses a lock directory under
tmp_path, never the live lock.
"""

from __future__ import annotations

import ctypes
import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location(
        "heavy_lock_status", ROOT / "tools" / "heavy_lock.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules["heavy_lock_status"] = mod
    spec.loader.exec_module(mod)
    return mod


hl = _load()


class _Kernel32:
    """Stands in for ``_k32()``: OpenProcess returns ``handle``."""

    def __init__(self, handle: int, exit_code: int = 259) -> None:
        self.handle, self.exit_code, self.closed = handle, exit_code, 0

    def OpenProcess(self, access, inherit, pid):
        return self.handle

    def GetExitCodeProcess(self, handle, ref):
        ref._obj.value = self.exit_code
        return 1

    def CloseHandle(self, handle):
        self.closed += 1
        return 1


def _windows(monkeypatch, k32: _Kernel32, last_error: int) -> None:
    monkeypatch.setattr(hl.sys, "platform", "win32")
    monkeypatch.setattr(hl, "_k32", lambda: k32)
    monkeypatch.setattr(hl, "_last_error", lambda: last_error)


def test_access_denied_is_alive_on_windows(monkeypatch):
    _windows(monkeypatch, _Kernel32(0), hl.ERROR_ACCESS_DENIED)
    assert hl.pid_alive(4242) is True


def test_other_open_failures_are_dead_on_windows(monkeypatch):
    for code in (87, 0, 6):  # ERROR_INVALID_PARAMETER: no such pid
        _windows(monkeypatch, _Kernel32(0), code)
        assert hl.pid_alive(4242) is False, code


def test_an_opened_process_is_judged_by_its_exit_code(monkeypatch):
    k = _Kernel32(1234, exit_code=259)  # STILL_ACTIVE
    _windows(monkeypatch, k, 0)
    assert hl.pid_alive(4242) is True and k.closed == 1
    k = _Kernel32(1234, exit_code=0)
    _windows(monkeypatch, k, 0)
    assert hl.pid_alive(4242) is False and k.closed == 1


def test_pid_alive_on_this_system():
    assert hl.pid_alive(os.getpid())
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait()
    assert not hl.pid_alive(gone.pid)
    if sys.platform == "win32":
        ctypes.WinDLL("kernel32", use_last_error=True)  # the library loads


def test_windows_status_skips_children_of_reused_pids(monkeypatch):
    # PID: (parent PID, creation time). 30 outlived the previous 10, and
    # 40 predates its apparent parent 20 even though it is newer than 10.
    procs = {
        10: (1, 100),
        20: (10, 200),
        21: (20, 200),  # equal creation times are valid
        30: (10, 90),
        31: (30, 300),
        40: (20, 150),
    }
    monkeypatch.setattr(hl.sys, "platform", "win32")
    monkeypatch.setattr(hl, "_win_parents", lambda: {p: v[0] for p, v in procs.items()})
    monkeypatch.setattr(hl, "_win_times", lambda p: (procs[p][1], 1.0))
    monkeypatch.setattr(hl, "_win_rss", lambda p: 1000)

    # Both holds are in the same snapshot. 30 still owns its own subtree.
    for table in (hl.process_table([10, 30]), hl.rss_table([10, 30])):
        assert hl._tree(table, 10) == {10, 20, 21}
        assert hl._tree(table, 30) == {30, 31}


def _files(d: Path) -> set[str]:
    out = set()
    for sub in (hl.queue_dir(d), hl.slots_dir(d), hl.cpu_dir(d), hl.lend_dir(d)):
        if sub.exists():
            out |= {f"{sub.name}/{f.name}" for f in sub.iterdir()}
    return out


def _dead_pid() -> int:
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


def test_status_removes_nothing_and_waiters_still_sweep(tmp_path, capsys):
    d = tmp_path / "heavy"
    me = {"system": hl.system(), "host": "h", "command": "c", "start": "x"}
    old = time.time() - 3600
    sd, q, cd, ld = (
        f(d) for f in (hl.slots_dir, hl.queue_dir, hl.cpu_dir, hl.lend_dir)
    )
    for sub in (sd, q, cd, ld):
        sub.mkdir(parents=True)
    # A hold whose process is gone, with its CPU sidecar and lend flag.
    dead = {**me, "pid": _dead_pid(), "slots": 4, "mem": 8.0, "lend": True}
    (sd / "dead.json").write_text(json.dumps(dead), encoding="utf-8")
    (cd / "dead.json").write_text("{}", encoding="utf-8")
    (ld / "dead.json").write_text('{"lend": true}', encoding="utf-8")
    # A live hold whose heartbeat stopped (stale), and an orphan sidecar.
    stale = {**me, "pid": os.getpid(), "slots": 2, "mem": 4.0}
    (sd / "stale.json").write_text(json.dumps(stale), encoding="utf-8")
    os.utime(sd / "stale.json", (old, old))
    (cd / "orphan.json").write_text("{}", encoding="utf-8")
    os.utime(cd / "orphan.json", (old, old))
    # A ticket of a gone waiter, and a stale one.
    for name, pid in (("dead", _dead_pid()), ("stale", os.getpid())):
        t = q / hl.ticket_name(now_ns=time.time_ns() - 10**9)
        t = t.with_name(t.name.replace(".json", f"-{name}.json"))
        t.write_text(json.dumps({**me, "pid": pid, "slots": 1, "mem": 1.0}))
        if name == "stale":
            os.utime(t, (old, old))
    before = _files(d)
    assert len(before) == 7

    calls: list = []
    real = hl._unlink
    hl._unlink = lambda *a, **k: calls.append(a) or real(*a, **k)
    try:
        hl.status(d, sample_s=0.05)
    finally:
        hl._unlink = real
    out = capsys.readouterr().out
    assert calls == [] and _files(d) == before
    assert "shared: 0/" in out  # the dead and stale holds are not counted
    # A waiter's poll (the default) still sweeps all of it.
    assert hl.live_shared(d) == [] and hl.live_tickets(d) == []
    assert _files(d) == set()


def test_read_only_listing_matches_the_sweeping_one(tmp_path):
    d = tmp_path / "heavy"
    f = hl.acquire_shared(d, ["live"], 0.02, 2, 1.0)
    try:
        assert hl.live_shared(d, sweep=False) == hl.live_shared(d)
        assert hl.live_tickets(d, sweep=False) == hl.live_tickets(d) == []
    finally:
        hl._unlink(f)


def test_a_waiters_sweep_keeps_an_access_denied_hold(tmp_path, monkeypatch):
    """A waiter's poll (``sweep=True``) keeps the hold and ticket of a process
    that ``OpenProcess`` refuses with ERROR_ACCESS_DENIED (issue #410)."""
    d = tmp_path / "heavy"
    sd, q = hl.slots_dir(d), hl.queue_dir(d)
    sd.mkdir(parents=True)
    q.mkdir(parents=True)
    # Windows records on any host: ``system()`` follows sys.platform.
    monkeypatch.setattr(hl, "system", lambda: "windows")
    me = {"system": "windows", "host": "h", "command": "c", "start": "x"}
    pid = _dead_pid()  # gone, but OpenProcess answers "access denied"
    (sd / "other.json").write_text(
        json.dumps({**me, "pid": pid, "slots": 2, "mem": 1.0}), encoding="utf-8"
    )
    t = q / hl.ticket_name(now_ns=time.time_ns())
    t.write_text(json.dumps({**me, "pid": pid, "slots": 1, "mem": 1.0}))
    _windows(monkeypatch, _Kernel32(0), hl.ERROR_ACCESS_DENIED)
    assert [j["pid"] for j in hl.live_shared(d)] == [pid]
    assert len(hl.live_tickets(d)) == 1
    assert (sd / "other.json").exists() and t.exists()
    # With "no such process" (87) the same poll sweeps both.
    _windows(monkeypatch, _Kernel32(0), 87)
    assert hl.live_shared(d) == [] and hl.live_tickets(d) == []
    assert not (sd / "other.json").exists() and not t.exists()
