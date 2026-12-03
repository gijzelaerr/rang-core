# SPDX-License-Identifier: MIT
"""tools/heavy_lock.py: ``lend``, late lending by a running hold
(research/lock-lend.md, 2026-11-30).

A hold started with ``run --no-lend``, or by an older copy, has no meter and
never lends. ``lend <pid|slot file>`` gives it a flag (``heavy-lend/``), marks
its slot file, and starts a detached meter on its pid. Every test uses a lock
directory under tmp_path, never the live lock.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


hl = _load("heavy_lock_lend_late", ROOT / "tools" / "heavy_lock.py")
POSIX_ONLY = pytest.mark.skipif(
    not Path("/proc").is_dir(), reason="late lending needs /proc"
)


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch):
    for var in (hl.DRAIN_VAR, hl.LEND_VAR):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(hl, "CAPACITY_SLOTS", 44)
    monkeypatch.setattr(hl, "CAPACITY_MEM_GB", 320.0)


def _iso(epoch_s: float) -> str:
    return datetime.fromtimestamp(epoch_s, timezone.utc).isoformat(timespec="seconds")


def _idle_cpu(peak=2.0, cores=36) -> dict:
    return {"tree_peak": peak, "tree_covered_s": 600.0, "host_peak": 12.0,
            "host_covered_s": 600.0, "host_cores": cores, "blind": None}  # fmt: skip


def _slot(d: Path, pid: int, slots=28, mem=128.0, old_format=False) -> Path:
    """A no-lend hold (or, ``old_format``, one of a copy without lending)."""
    sd = hl.slots_dir(d)
    sd.mkdir(parents=True, exist_ok=True)
    # Two slots of one pid can share a Windows clock tick: keep the names apart.
    n = len(list(sd.iterdir()))
    f = sd / f"{hl.system()}-{pid}-{time.time_ns() + n}.json"
    info = {"system": hl.system(), "host": "test", "pid": pid, "slots": slots,
            "mem": mem, "command": "H", "start": _iso(time.time() - 3600)}  # fmt: skip
    if not old_format:
        info["lend"] = False
    f.write_text(json.dumps(info), encoding="utf-8")
    return f


def _flag(d: Path, f: Path, on=True) -> None:
    hl.lend_dir(d).mkdir(parents=True, exist_ok=True)
    (hl.lend_dir(d) / f.name).write_text(
        json.dumps({"lend": on, "since": "2026-11-30T10:40:00+00:00"}), encoding="utf-8"
    )


def _ticket(d: Path, slots=2, mem=12.0) -> Path:
    q = hl.queue_dir(d)
    q.mkdir(parents=True, exist_ok=True)
    t = q / hl.ticket_name("normal")
    t.write_text(json.dumps({"slots": slots, "mem": mem, "drain_s": 900.0,
                             "lend": True}), encoding="utf-8")  # fmt: skip
    return t


def _verdict(d: Path, t: Path):
    return hl.decide(hl.live_tickets(d), t, hl.live_shared(d), d.exists())


@pytest.mark.parametrize("old_format", [False, True])
def test_flag_makes_a_no_lend_hold_lend_and_a_borrower_is_admitted(
    tmp_path, old_format
):
    """nash 2026-11-30: H (28 slots, ~2 cores) beside 22 other booked slots."""
    d = tmp_path / "heavy"
    h = _slot(d, os.getpid(), old_format=old_format)
    _slot(d, os.getpid(), slots=16, mem=96.0)  # counts at its booking
    assert hl.write_cpu(d, h, _idle_cpu())
    t = _ticket(d)
    assert _verdict(d, t)[0] is None  # measured, but it does not lend
    _flag(d, h)
    assert _verdict(d, t) == ("borrow", "head of the queue, on lent CPU")
    hold = next(j for j in hl.live_shared(d) if j["slots"] == 28)
    assert hl.lender_use(hold) == 4  # ceil(2 + max(2, 0.5))
    # A holder that rewrites its slot file without the mark keeps lending.
    info = json.loads(h.read_text(encoding="utf-8"))
    info.pop("lend_late", None)
    h.write_text(json.dumps(info), encoding="utf-8")
    assert _verdict(d, t)[0] == "borrow"
    _flag(d, h, on=False)  # --off wins over a slot file marked "lend": true
    info["lend"] = True
    h.write_text(json.dumps(info), encoding="utf-8")
    assert _verdict(d, t)[0] is None


def test_memory_is_never_lent_late(tmp_path):
    d = tmp_path / "heavy"
    h = _slot(d, os.getpid(), mem=300.0)
    assert hl.write_cpu(d, h, _idle_cpu())
    _flag(d, h)
    assert _verdict(d, _ticket(d, slots=20, mem=24.0))[0] is None  # 324 > 320 GB


def test_status_shows_late_lending(tmp_path, capsys):
    d = tmp_path / "heavy"
    h = _slot(d, os.getpid())
    hl.status(d, sample_s=0.05)
    assert "no-lend" in capsys.readouterr().out
    assert hl.write_cpu(d, h, _idle_cpu())
    _flag(d, h)
    hl.status(d, sample_s=0.05)
    out = capsys.readouterr().out
    assert "lends late, since 2026-11-30T10:40:00+00:00" in out
    assert "sustained ~2.0 cores, lends 24" in out
    assert "no-lend" not in out


def test_flags_of_gone_holds_are_swept(tmp_path):
    d = tmp_path / "heavy"
    h = _slot(d, os.getpid())
    _flag(d, h)
    hl._unlink(h)
    flag = hl.lend_dir(d) / h.name
    far = time.time() - hl.STALE_TICKET_S - 5
    os.utime(flag, (far, far))
    hl.live_shared(d)
    assert not flag.exists()


def test_cli_dispatches_lend(monkeypatch, tmp_path):
    monkeypatch.setenv("RANG_HEAVY_LOCK", str(tmp_path / "heavy"))
    seen = []
    monkeypatch.setattr(
        hl, "lend_on", lambda d, ref, every: seen.append(("on", ref)) or 0
    )
    monkeypatch.setattr(hl, "lend_off", lambda d, ref: seen.append(("off", ref)) or 0)
    assert hl.main(["lend", "1790672"]) == 0
    assert hl.main(["lend", "--off", "linux-1-2.json"]) == 0
    assert seen == [("on", "1790672"), ("off", "linux-1-2.json")]


@pytest.mark.skipif(Path("/proc").is_dir(), reason="hosts without /proc only")
def test_lend_refuses_without_proc(tmp_path):
    d = tmp_path / "heavy"
    _slot(d, os.getpid())
    assert hl.lend_on(d, str(os.getpid())) == 2
    assert not hl.lend_dir(d).exists()


def _wait_for(cond, timeout=20.0) -> None:
    deadline = time.monotonic() + timeout
    while not cond():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.05)


def _sleeper() -> subprocess.Popen:
    burn = "import time\nt=time.time()\nwhile time.time()-t<0.3: pass\ntime.sleep(600)"
    return subprocess.Popen([sys.executable, "-c", burn])


@POSIX_ONLY
@pytest.mark.parametrize("old_format", [False, True])
def test_lend_meters_the_hold_until_off_and_ends_with_it(tmp_path, capsys, old_format):
    d = tmp_path / "heavy"
    hold = _sleeper()
    try:
        f = _slot(d, hold.pid, old_format=old_format)
        assert hl.lend_on(d, str(hold.pid), every=0.2) == 0
        info = json.loads(f.read_text(encoding="utf-8"))
        assert info["lend"] is True and info["lend_late"]
        assert info["slots"] == 28 and info["command"] == "H"  # nothing else changed
        side = hl.cpu_dir(d) / f.name
        _wait_for(side.exists)
        _wait_for(lambda: (hl.read_late(d, f) or {}).get("meter"))
        meter = int(hl.read_late(d, f)["meter"])
        rec = json.loads(side.read_text(encoding="utf-8"))
        assert rec["blind"] is None and rec["host_cores"] > 0
        # Asked again: one meter only.
        assert hl.lend_on(d, f.stem, every=0.2) == 0
        assert "already lends late" in capsys.readouterr().out
        # --off: the meter exits, its sidecar goes, the slot file says no-lend.
        assert hl.lend_off(d, str(hold.pid), timeout=10) == 0
        assert not hl._running(meter)
        assert not side.exists() and not (hl.lend_dir(d) / f.name).exists()
        info = json.loads(f.read_text(encoding="utf-8"))
        assert info["lend"] is False and "lend_late" not in info
        (j,) = hl.live_shared(d)
        assert hl.lender_use(j) is None
        # On again, then the hold ends: the meter follows it.
        assert hl.lend_on(d, f.name, every=0.2) == 0
        _wait_for(lambda: (hl.read_late(d, f) or {}).get("meter"))
        meter = int(hl.read_late(d, f)["meter"])
        _wait_for(side.exists)
    finally:
        hold.kill()
        hold.wait()
    _wait_for(lambda: not hl._running(meter))
    assert not side.exists()
    assert not (hl.lend_dir(d) / f.name).exists()


@POSIX_ONLY
def test_lend_refuses_borrowed_and_gone_holds(tmp_path, capsys):
    d = tmp_path / "heavy"
    f = _slot(d, os.getpid())
    info = json.loads(f.read_text(encoding="utf-8"))
    info["borrow"] = 2
    f.write_text(json.dumps(info), encoding="utf-8")
    assert hl.lend_on(d, str(os.getpid())) == 2
    assert hl.lend_on(d, "999999999") == 2  # no such hold
    info.pop("borrow")
    info["lend"] = True
    f.write_text(json.dumps(info), encoding="utf-8")
    assert hl.lend_on(d, str(os.getpid())) == 0
    assert "already lends (its own meter)" in capsys.readouterr().out
    assert not hl.lend_dir(d).exists()
