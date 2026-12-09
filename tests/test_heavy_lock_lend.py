# SPDX-License-Identifier: MIT
"""tools/heavy_lock.py: lending idle booked CPU (research/lock-lend.md).

A shared ticket whose booked slots do not fit may start on CPU that the
running holds booked but, by their own sustained measurement, do not use:
memory at booked figures, cores within the lenders' effective use, every host
figure and the overbooking cap. Every test uses a lock directory under
tmp_path, never the live lock. ``tests/data/heavy_lock_main_32c46fc3.py`` is
main's helper before this change (the copy running on glacier and nash when
it was written), loaded beside the new one for the compatibility tests.
"""

from __future__ import annotations

import importlib.util
import json
import math
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
OLD = ROOT / "tests" / "data" / "heavy_lock_main_32c46fc3.py"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


hl = _load("heavy_lock_lend", ROOT / "tools" / "heavy_lock.py")
old = _load("heavy_lock_old_32c46fc3", OLD)

MIN = 60 * 10**9
NOW_S = 1_800_000_000
NOW = NOW_S * 10**9


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch):
    """The host's own lock settings must not change these tests."""
    for var in (hl.DRAIN_VAR, hl.LEND_VAR):
        monkeypatch.delenv(var, raising=False)


def _capacity(monkeypatch, slots=36, mem=192.0, mod=hl):
    monkeypatch.setattr(mod, "CAPACITY_SLOTS", slots)
    monkeypatch.setattr(mod, "CAPACITY_MEM_GB", mem)


def _iso(epoch_s: float) -> str:
    return datetime.fromtimestamp(epoch_s, timezone.utc).isoformat(timespec="seconds")


def _cpu(
    peak, covered=600.0, host=None, host_cores=36, blind=None, host_covered=600.0
) -> dict:
    return {
        "tree_peak": peak,
        "tree_covered_s": covered,
        "host_peak": peak if host is None else host,
        "host_covered_s": host_covered,
        "host_cores": host_cores,
        "blind": blind,
    }


def _hold(slots, mem, peak=None, age_s=3600.0, lend=True, borrow=0, **cpu) -> dict:
    """A live shared hold as `live_shared` returns it (new format)."""
    j = {
        "slots": slots,
        "mem": mem,
        "pid": 1,
        "system": hl.system(),
        "start": _iso(NOW_S - age_s),
        "lend": lend,
    }
    if borrow:
        j["borrow"] = borrow
    if peak is not None or cpu:
        j["_cpu"] = _cpu(peak, **cpu)
    return j


def _old_hold(slots, mem) -> dict:
    """A hold registered by main's helper: no lend key, no measurement."""
    return {"slots": slots, "mem": mem, "pid": 1, "system": hl.system(),
            "start": _iso(NOW_S - 3600)}  # fmt: skip


def _t(q: Path, at_ns: int, priority: str = "normal") -> Path:
    return q / hl.ticket_name(priority, at_ns)


def _new(slots, mem, drain_min=15.0, lend=True) -> dict:
    return {"slots": slots, "mem": mem, "drain_s": drain_min * 60.0,
            "lend": lend and slots is not None}  # fmt: skip


def _old_ticket(slots, mem, drain_min=15.0) -> dict:
    """A ticket written by main's helper (backfill-aware, no lend key)."""
    return {"slots": slots, "mem": mem, "drain_s": drain_min * 60.0}


# --- the rule (`decide`, no threads, no clock) --------------------------------


def test_nash_case_head_borrows_idle_booked_cpu(tmp_path, monkeypatch):
    """The UHF gate books 32 of 36 slots and sustains 17 cores: effective use
    ceil(17 + 4.25) = 22, so an 8-slot head starts on lent CPU (overbooked 4
    of a cap of 9). A second 8-slot ticket then does not (22 + 8 + 8 > 36)."""
    _capacity(monkeypatch)
    head = _t(tmp_path, NOW - 5 * MIN)
    queue = [(head, _new(8, 16.0))]
    uhf = _hold(32, 128.0, peak=17.0)
    assert hl.lender_use(uhf) == 22
    verdict, why = hl.decide(queue, head, [uhf], False, NOW)
    assert verdict == "borrow", why
    # Booked room alone would keep it waiting: the measurement is what lends.
    assert hl.decide(queue, head, [_old_hold(32, 128.0)], False, NOW)[0] is None
    started = _hold(8, 16.0, age_s=0, lend=False, borrow=4)
    nxt = _t(tmp_path, NOW - 4 * MIN)
    queue = [(nxt, _new(8, 16.0))]
    assert hl.decide(queue, nxt, [uhf, started], False, NOW)[0] is None
    assert hl.decide([(nxt, _new(2, 4.0))], nxt, [uhf, started], False, NOW)[0] == (
        "borrow"
    )


def test_cores_bound_uses_the_project_share_not_the_host(tmp_path, monkeypatch):
    """nash's note caps the lock at 24 of 36 cores; a 32-slot hold then runs
    alone as an oversized job (the cap's base is its booking) and lends only
    what keeps effective use within the 24."""
    _capacity(monkeypatch, slots=24)
    head = _t(tmp_path, NOW)
    uhf = _hold(32, 128.0, peak=17.0)  # effective 22
    assert hl.decide([(head, _new(2, 4.0))], head, [uhf], False, NOW)[0] == "borrow"
    assert hl.decide([(head, _new(3, 4.0))], head, [uhf], False, NOW)[0] is None
    idle = _hold(32, 128.0, peak=6.0)  # effective 8: 16 by cores, cap 6
    assert hl.decide([(head, _new(6, 4.0))], head, [idle], False, NOW)[0] == "borrow"
    assert hl.decide([(head, _new(7, 4.0))], head, [idle], False, NOW)[0] is None


@pytest.mark.parametrize(
    "lender",
    [
        _old_hold(32, 128.0),  # main's helper: no measurement
        _hold(32, 128.0, peak=17.0, lend=False),  # run --no-lend
        _hold(32, 128.0, peak=17.0, lend=False, borrow=4, covered=540.0),  # borrowed,
        # window not yet full (a measured borrowed hold lends: test_borrowed_*)
        _hold(32, 128.0, peak=17.0, blind="wsl.exe in the tree"),
        _hold(32, 128.0, peak=17.0, covered=540.0),  # window not yet full
        _hold(32, 128.0, peak=None, host=17.0),  # no tree figure
        _hold(32, 128.0, peak=17.0, host=30.0),  # host busy: 30 + 7.5 + 8 > 36
        _hold(32, 128.0, peak=17.0, host_cores=16),  # the measuring system's cores
        _hold(32, 128.0, peak=26.0),  # effective 33: no room
    ],
    ids=[
        "old-hold",
        "no-lend",
        "borrowed",
        "blind",
        "young-window",
        "no-tree-figure",
        "host-busy",
        "host-cores",
        "busy-tree",
    ],
)
def test_no_lending_from(tmp_path, monkeypatch, lender):
    _capacity(monkeypatch)
    head = _t(tmp_path, NOW)
    verdict, why = hl.decide([(head, _new(8, 16.0))], head, [lender], False, NOW)
    assert verdict is None, why


def test_no_lending_without_a_host_figure_or_when_switched_off(tmp_path, monkeypatch):
    _capacity(monkeypatch)
    head = _t(tmp_path, NOW)
    queue = [(head, _new(8, 16.0))]
    uhf = _hold(32, 128.0, peak=17.0)
    uhf["_cpu"]["host_peak"] = None
    assert hl.decide(queue, head, [uhf], False, NOW)[0] is None
    uhf = _hold(32, 128.0, peak=17.0)
    uhf["_cpu"]["host_covered_s"] = 300.0
    assert hl.decide(queue, head, [uhf], False, NOW)[0] is None
    uhf = _hold(32, 128.0, peak=17.0)
    assert hl.decide(queue, head, [uhf], False, NOW)[0] == "borrow"
    monkeypatch.setenv(hl.LEND_VAR, "0")
    assert hl.decide(queue, head, [uhf], False, NOW)[0] is None
    monkeypatch.setenv(hl.LEND_VAR, "0.1")  # cap 3 < overbooking 4
    assert hl.decide(queue, head, [uhf], False, NOW)[0] is None
    monkeypatch.setenv(hl.LEND_VAR, "nonsense")  # the default, 0.25
    assert hl.decide(queue, head, [uhf], False, NOW)[0] == "borrow"


def test_memory_is_never_lent_and_young_holds_count_booked(tmp_path, monkeypatch):
    _capacity(monkeypatch)
    head = _t(tmp_path, NOW)
    uhf = _hold(32, 128.0, peak=17.0)
    assert hl.decide([(head, _new(8, 64.1))], head, [uhf], False, NOW)[0] is None
    assert hl.decide([(head, _new(8, 64.0))], head, [uhf], False, NOW)[0] == "borrow"
    # A 2-slot hold that started 1 min ago counts booked in both bounds:
    # cores 22 + 2 + 8 = 32 <= 36, host 22 + 2 (not yet in its figure) + 8.
    young = _hold(2, 2.0, age_s=60)
    assert hl.decide([(head, _new(8, 16.0))], head, [uhf, young], False, NOW)[0] == (
        "borrow"
    )
    # An 8-slot one: cores 22 + 8 + 8 = 38 > 36.
    young4 = _hold(8, 2.0, age_s=60)
    assert (
        hl.decide([(head, _new(8, 16.0))], head, [uhf, young4], False, NOW)[0] is None
    )


def test_who_never_borrows(tmp_path, monkeypatch):
    _capacity(monkeypatch)
    head = _t(tmp_path, NOW)
    uhf = _hold(32, 128.0, peak=17.0)
    for info in (
        _new(None, 0.0),  # exclusive
        _new(8, 16.0, lend=False),  # run --no-lend
        _old_ticket(8, 16.0),  # main's helper: starts only by booking
    ):
        verdict, why = hl.decide([(head, info)], head, [uhf], False, NOW)
        assert verdict is None, (info, why)
    assert hl.decide([(head, _new(8, 16.0))], head, [uhf], True, NOW)[0] is None


def test_queue_order_gates(tmp_path, monkeypatch):
    _capacity(monkeypatch)
    uhf = _hold(32, 128.0, peak=17.0)
    head, a, b = (_t(tmp_path, NOW - k * MIN) for k in (5, 4, 3))
    # A head that could borrow holds back a later ticket that could too.
    queue = [(head, _new(8, 16.0)), (a, _new(2, 2.0))]
    verdict, why = hl.decide(queue, a, [uhf], False, NOW)
    assert verdict is None and "lent CPU" in why
    # Behind a head that can do neither (an old ticket), within its drain
    # limit: later tickets borrow, earlier ones reserved first.
    queue = [(head, _old_ticket(8, 16.0)), (a, _new(8, 16.0)), (b, _new(8, 16.0))]
    verdict, why = hl.decide(queue, a, [uhf], False, NOW)
    assert verdict == "backfill+borrow", why
    assert hl.decide(queue, b, [uhf], False, NOW)[0] is None  # a's room reserved
    # Past the head's drain limit: nothing starts past it.
    late = NOW + 11 * MIN
    verdict, why = hl.decide(queue, a, [uhf], False, late)
    assert verdict is None and "draining" in why
    # Never past a critical head, even one that cannot start.
    crit = _t(tmp_path, NOW - 1 * MIN, "critical")
    queue = sorted([(crit, _new(None, 0.0)), (a, _new(2, 2.0))])
    verdict, why = hl.decide(queue, a, [uhf], False, NOW)
    assert verdict is None and "critical" in why
    # A critical shared head may itself borrow (unless --no-lend).
    queue = [(crit, _new(8, 16.0))]
    assert hl.decide(queue, crit, [uhf], False, NOW)[0] == "borrow"
    queue = [(crit, _new(8, 16.0, lend=False))]
    assert hl.decide(queue, crit, [uhf], False, NOW)[0] is None


def test_no_measurement_means_the_old_verdicts(tmp_path, monkeypatch):
    """Without sidecars the new `decide` answers exactly as main's."""
    _capacity(monkeypatch, slots=16, mem=48.0)
    _capacity(monkeypatch, slots=16, mem=48.0, mod=old)
    head, a, b = (_t(tmp_path, NOW - k * MIN) for k in (5, 4, 3))
    holds = [_old_hold(12, 6.0), _hold(2, 2.0)]
    cases = [
        [(head, _new(4, 46.0)), (a, _new(1, 2.0)), (b, _new(2, 30.0))],
        [(head, _new(None, 0.0)), (a, _new(2, 2.0)), (b, _new(1, 1.0))],
        [(head, _new(2, 2.0)), (a, _new(2, 2.0))],
        [(head, _old_ticket(8, 2.0)), (a, _old_ticket(1, 1.0)), (b, _new(1, 1.0))],
    ]
    for queue in cases:
        for me, _ in queue:
            for now in (NOW, NOW + 20 * MIN):
                got = hl.decide(queue, me, holds, False, now)[0]
                assert got == old.decide(queue, me, holds, False, now)[0], queue


# --- the measurement ------------------------------------------------------------


def _series(rates, every=20.0, t0=0.0):
    """Cumulative CPU-seconds samples for per-interval rates (cores)."""
    out, total, t = [(t0, 0.0)], 0.0, t0
    for r in rates:
        t += every
        total += r * every
        out.append((t, total))
    return out


def test_sustained_peak_of_one_minute_means_over_ten_minutes():
    peak, covered = hl.sustained(_series([4.0] * 45))  # 15 min at 4 cores
    assert peak == pytest.approx(4.0) and covered >= 600
    # One 20 s burst at 16 cores amid 2: the 1-min mean is (16 + 2 + 2) / 3.
    peak, _ = hl.sustained(_series([2.0] * 20 + [16.0] + [2.0] * 20))
    assert peak == pytest.approx(20.0 / 3)
    # A burst older than the window is forgotten.
    peak, covered = hl.sustained(_series([16.0] * 3 + [2.0] * 40))
    assert peak == pytest.approx(2.0) and covered >= 600
    # Five minutes of history: a figure, but not a full window.
    peak, covered = hl.sustained(_series([3.0] * 15))
    assert peak == pytest.approx(3.0) and covered == pytest.approx(300)
    # Under a minute: no figure; a falling total counts as zero.
    assert hl.sustained(_series([3.0] * 2))[0] is None
    assert hl.sustained([(0, 50.0), (30, 40.0), (60, 30.0)])[0] == 0.0
    assert hl.sustained([]) == (None, 0.0)


def _bare_meter(monkeypatch, tree, host, names=frozenset({"python3"})):
    """A Meter whose readings come from the iterators `tree` and `host`; no Job
    Object is created, so pytest itself is never put into one."""
    m = hl.Meter.__new__(hl.Meter)
    m.root, m.tree, m.host, m.cores = 1, [], [], 0
    m.blind, m.job, m.tree_ok = None, None, True
    monkeypatch.setattr(hl, "_proc_tree_cpu", lambda root: (next(tree), set(names)))
    monkeypatch.setattr(hl, "_proc_host_cpu", lambda: (next(host), 36))
    monkeypatch.setattr(hl, "_win_host_cpu", lambda: (next(host), 36))
    return m


def test_meter_record_feeds_lender_use(monkeypatch):
    tree = iter(i * 20 * 6.0 for i in range(100))  # 6 cores
    host = iter(i * 20 * 9.0 for i in range(100))  # 9 cores host-wide
    m = _bare_meter(monkeypatch, tree, host)
    for i in range(33):
        m.sample(now=i * 20.0)
    rec = m.record()
    assert rec["tree_peak"] == pytest.approx(6.0)
    assert rec["host_peak"] == pytest.approx(9.0) and rec["host_cores"] == 36
    assert rec["tree_covered_s"] >= 600 and rec["blind"] is None
    rec["job"] = hl.JOB_MARK  # no job here; a Windows record needs the mark
    hold = {"slots": 32, "mem": 1.0, "lend": True, "_cpu": rec}
    assert hl.lender_use(hold) == 8  # 6 + max(2, 1.5)
    # The series are trimmed to about the window.
    assert m.tree[-1][0] - m.tree[0][0] <= hl.LEND_WINDOW_S + 5 * hl.METER_EVERY_S


def test_meter_turns_blind_for_good(monkeypatch):
    names = {"python3", "docker"}
    m = _bare_meter(monkeypatch, iter(range(0, 10**6, 100)), iter(range(10**6)), names)
    m.sample(now=0.0)
    assert m.blind == "docker in the tree"
    monkeypatch.setattr(hl, "_proc_tree_cpu", lambda root: (5.0, {"python3"}))
    m.sample(now=20.0)
    assert m.record()["blind"] == "docker in the tree"


METER_PROBE = r"""
import importlib.util, json, subprocess, sys, time
spec = importlib.util.spec_from_file_location("hl", sys.argv[1])
hl = importlib.util.module_from_spec(spec); spec.loader.exec_module(hl)
def breakaway():  # a child asking to leave its job (Windows only)
    if sys.platform != "win32":
        return None
    try:
        subprocess.run([sys.executable, "-c", "pass"], check=True,
                       creationflags=0x01000000)  # CREATE_BREAKAWAY_FROM_JOB
        return True
    except OSError:
        return False
before = breakaway()
m = hl.Meter()
after = breakaway()
t0 = m._tree_cpu()
h0 = (hl._win_host_cpu() if sys.platform == "win32" else hl._proc_host_cpu())
burn = "import time\nt=time.process_time()\nwhile time.process_time()-t<1.0: pass"
subprocess.run([sys.executable, "-c", burn], check=True)  # exits before t1
t1 = m._tree_cpu()
h1 = (hl._win_host_cpu() if sys.platform == "win32" else hl._proc_host_cpu())
print(json.dumps({"tree": None if t0 is None else t1 - t0,
                  "host": None if h0 is None else h1[0] - h0[0],
                  "blind": m.blind, "ok": m.tree_ok,
                  "breakaway": [before, after]}))
"""


@pytest.mark.skipif(
    sys.platform not in ("win32", "linux"), reason="Job Object or /proc only"
)
def test_meter_counts_a_child_that_has_exited():
    """In a subprocess: on Windows the Meter puts its own process into a Job
    Object, which must never be pytest."""
    out = subprocess.run(
        [sys.executable, "-c", METER_PROBE, str(ROOT / "tools" / "heavy_lock.py")],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got["ok"] and got["blind"] is None
    assert got["tree"] >= 0.8, got  # the child's 1 s, reaped before the read
    assert got["host"] >= 0.8, got
    # The meter's Job Object allows breakaway: a child that asks for it still
    # starts wherever it could start without the meter.
    before, after = got["breakaway"]
    assert after == before or after is True, got


# --- files: sidecars, slot-file marks, status -----------------------------------


def _lender_files(d: Path, slots, mem, peak, host_cores=16, age_s=3600.0) -> Path:
    """A measured, lending hold of this process with an old start."""
    sd = hl.slots_dir(d)
    sd.mkdir(parents=True, exist_ok=True)
    f = sd / f"{hl.system()}-{os.getpid()}-{time.time_ns()}.json"
    info = {"system": hl.system(), "host": "test", "pid": os.getpid(),
            "slots": slots, "mem": mem, "command": "lender",
            "start": _iso(time.time() - age_s), "lend": True}  # fmt: skip
    f.write_text(json.dumps(info), encoding="utf-8")
    assert hl.write_cpu(d, f, _cpu(peak, host_cores=host_cores))
    return f


def test_sidecar_is_attached_while_fresh_and_swept_with_its_hold(tmp_path):
    d = tmp_path / "heavy"
    f = _lender_files(d, 16, 8.0, 1.0)
    (hold,) = hl.live_shared(d)
    assert hold["_cpu"]["tree_peak"] == 1.0
    side = hl.cpu_dir(d) / f.name
    past = time.time() - hl.METER_STALE_S - 5
    os.utime(side, (past, past))
    (hold,) = hl.live_shared(d)
    assert "_cpu" not in hold  # stale: no lending from it
    (hl.cpu_dir(d) / "x.json.tmp99").write_text("{", encoding="utf-8")
    torn = hl.cpu_dir(d) / "torn.json"
    torn.write_text("{", encoding="utf-8")
    hl._unlink(f)
    far = time.time() - hl.STALE_TICKET_S - 5
    for p in hl.cpu_dir(d).iterdir():
        os.utime(p, (far, far))
    assert hl.live_shared(d) == []
    assert list(hl.cpu_dir(d).iterdir()) == []


def _wait_for(cond, timeout=15.0) -> None:
    deadline = time.monotonic() + timeout
    while not cond():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.01)


def test_race_several_borrowers_stay_within_the_cap(tmp_path, monkeypatch, capsys):
    """16 slots, cap 4. One hold books all 16 and sustains 1 core (effective
    3). Six 2-slot waiters race: exactly two start on lent CPU (overbooking
    4), the rest wait; when the lender leaves, they start by booking."""
    _capacity(monkeypatch, slots=16, mem=48.0)
    d = tmp_path / "heavy"
    lender = _lender_files(d, 16, 8.0, 1.0)
    got: list[Path] = []
    lock = threading.Lock()

    def waiter(i: int) -> None:
        f = hl.acquire_shared(d, [f"w{i}"], 0.02, 2, 2.0)
        with lock:
            got.append(f)

    threads = [
        threading.Thread(target=waiter, args=(i,), daemon=True) for i in range(6)
    ]
    q = hl.queue_dir(d)
    for i, t in enumerate(threads):
        # Threads share a pid: one ticket at a time, with distinct times.
        t.start()
        _wait_for(lambda i=i: len(list(q.glob("*.json"))) + len(got) > i)
        seen = time.time_ns()
        while time.time_ns() <= seen:
            time.sleep(0.001)
    _wait_for(lambda: len(got) >= 2)
    time.sleep(1.0)  # 50 more polls each
    assert len(got) == 2
    for f in got:
        info = json.loads(f.read_text(encoding="utf-8"))
        assert info["borrow"] == 2 and info["lend"] is False
    hl.status(d, sample_s=0.01)
    out = capsys.readouterr().out
    assert "borrowed 2" in out and "lends 13" in out
    assert "overbooked 4 of cap 4" in out
    hl._unlink(hl.cpu_dir(d) / lender.name)
    hl._unlink(lender)
    for t in threads:
        t.join(timeout=15)
    assert len(got) == 6
    later = [json.loads(f.read_text(encoding="utf-8")) for f in got[2:]]
    assert all("borrow" not in j and j["lend"] is True for j in later)
    for f in got:
        hl._unlink(f)


# --- compatibility with main's helper on the same lock directory ----------------


def test_old_hold_lends_nothing_to_a_new_waiter(tmp_path, monkeypatch):
    _capacity(monkeypatch, slots=8, mem=16.0)
    _capacity(monkeypatch, slots=8, mem=16.0, mod=old)
    d = tmp_path / "heavy"
    hold = old.acquire_shared(d, ["old"], 0.02, 8, 2.0)
    got: list = []
    t = threading.Thread(
        target=lambda: got.append(hl.acquire_shared(d, ["new"], 0.02, 2, 2.0)),
        daemon=True,
    )
    t.start()
    time.sleep(0.5)
    assert got == []  # no measurement, no lending
    old._unlink(hold)
    t.join(timeout=10)
    assert got and "borrow" not in json.loads(got[0].read_text(encoding="utf-8"))
    hl._unlink(got[0])


def test_old_waiter_waits_behind_a_borrower_and_old_status_reads_new_files(
    tmp_path, monkeypatch, capsys
):
    _capacity(monkeypatch, slots=16, mem=48.0)
    _capacity(monkeypatch, slots=16, mem=48.0, mod=old)
    d = tmp_path / "heavy"
    lender = _lender_files(d, 16, 8.0, 1.0)
    borrower = hl.acquire_shared(d, ["new"], 0.02, 2, 2.0)
    assert json.loads(borrower.read_text(encoding="utf-8"))["borrow"] == 2
    got: list = []
    t = threading.Thread(
        target=lambda: got.append(old.acquire_shared(d, ["old"], 0.02, 2, 2.0)),
        daemon=True,
    )
    t.start()
    time.sleep(0.5)
    assert got == []  # the old waiter never borrows: 18 of 16 booked
    old.status(d, sample_s=0.01)  # main's status on the new files
    out = capsys.readouterr().out
    assert "shared: 18/16 slots" in out and "queue 1:" in out
    # A new waiter behind the old head (which cannot borrow) may borrow
    # within the head's drain limit, as backfill does: overbooked 2 + 2 is
    # within the cap of 4.
    got_new: list = []
    tn = threading.Thread(
        target=lambda: got_new.append(hl.acquire_shared(d, ["n2"], 0.02, 2, 2.0)),
        daemon=True,
    )
    tn.start()
    tn.join(timeout=10)
    assert got_new and json.loads(got_new[0].read_text(encoding="utf-8"))["backfill"]
    hl._unlink(got_new[0])
    hl._unlink(borrower)
    assert got == []  # still 16 of 16 booked by the lender
    hl._unlink(hl.cpu_dir(d) / lender.name)
    hl._unlink(lender)
    t.join(timeout=10)
    assert got
    old._unlink(got[0])


def test_cli_no_lend_and_the_variable(monkeypatch):
    assert hl.lend_fraction() == hl.LEND_DEFAULT
    monkeypatch.setenv(hl.LEND_VAR, "2")
    assert hl.lend_fraction() == 1.0
    monkeypatch.setenv(hl.LEND_VAR, "-1")
    assert hl.lend_fraction() == 0.0
    seen = {}

    def fake(*a, **k):
        seen["a"], seen["k"] = a, k
        return 0

    monkeypatch.setattr(hl, "run", fake)
    hl.main(["run", "--slots", "2", "--no-lend", "--", "x"])
    assert seen["k"] == {"no_lend": True}
    hl.main(["run", "--slots", "2", "--", "x"])
    assert seen["k"] == {}


def test_a_failing_meter_never_stops_the_heartbeat(tmp_path):
    """A stale slot file would drop the hold's booking from every count."""

    class Broken:
        def sample(self, now=None):
            raise RuntimeError("measurement failed")

    d = tmp_path / "heavy"
    hold = hl.acquire_shared(d, ["h"], 0.02, 1, 1.0)
    past = time.time() - 100
    os.utime(hold, (past, past))
    stop = threading.Event()
    beat = threading.Thread(
        target=hl._heartbeat, args=(hold, stop, 0.02, Broken(), d), daemon=True
    )
    beat.start()
    _wait_for(lambda: hold.stat().st_mtime > past + 50)
    time.sleep(0.1)
    assert beat.is_alive()
    stop.set()
    beat.join(timeout=5)
    assert not (hl.cpu_dir(d) / hold.name).exists()
    hl._unlink(hold)


# --- 2026-12-09: bursty holds and borrowed holds lend ------------------------


def test_bursty_hold_lends_on_its_five_minute_figure(tmp_path, monkeypatch):
    """nash 2026-12-09: 8-16 slot holds averaged 1-7 cores, but a 1-minute
    burst near the booking made every one lend 0. The meter's 5-minute figure
    (``tree_lend``) is what a hold lends against when it writes one."""
    _capacity(monkeypatch, slots=44)
    monkeypatch.setattr(hl, "CAPACITY_MEM_GB", 320.0)
    # 4 minutes at 1 core, then 1 minute at 16, twice over.
    rates = ([1.0] * 12 + [16.0] * 3) * 3
    series, total = [], 0.0
    for i, r in enumerate(rates):
        series.append((i * 20.0, total))
        total += r * 20.0
    peak, covered = hl.sustained(series)
    five, _ = hl.sustained(series, span_s=hl.LEND_TREE_SPAN_S)
    assert covered >= 600 and peak == pytest.approx(16.0) and five < 5.0
    old = _hold(16, 32.0, peak=peak)  # an older meter: tree_peak only
    new = _hold(16, 32.0, peak=peak)
    new["_cpu"]["tree_lend"] = five
    assert hl.lender_use(old) == 16  # lends nothing, as before
    assert hl.lender_use(new) == math.ceil(five + 2.0)  # lends the rest
    head = _t(tmp_path, NOW)
    busy = _hold(28, 64.0)  # unmeasured: counts at its booking
    q = [(head, _new(8, 16.0))]
    assert hl.decide(q, head, [busy, old], False, NOW)[0] is None
    assert hl.decide(q, head, [busy, new], False, NOW)[0] == "borrow"
    # Memory is never lent: the same ticket over the free memory waits.
    q = [(head, _new(8, 230.0))]
    assert hl.decide(q, head, [busy, new], False, NOW)[0] is None


def test_meter_writes_the_five_minute_figure(monkeypatch):
    rates = iter(([1.0] * 12 + [16.0] * 3) * 3)
    totals = []
    t = 0.0
    for r in rates:
        totals.append(t)
        t += r * 20.0
    host = iter(i * 20 * 9.0 for i in range(100))
    m = _bare_meter(monkeypatch, iter(totals), host)
    for i in range(len(totals)):
        m.sample(now=i * 20.0)
    rec = m.record()
    assert rec["tree_peak"] == pytest.approx(16.0)
    assert rec["tree_lend"] < 5.0 and rec["tree_lend_span_s"] == hl.LEND_TREE_SPAN_S


def test_borrowed_holds_lend_once_measured(tmp_path, monkeypatch):
    _capacity(monkeypatch, slots=44)
    monkeypatch.setattr(hl, "CAPACITY_MEM_GB", 320.0)
    b = _hold(16, 32.0, peak=1.5, lend=False, borrow=8)
    assert hl.lender_use(b) == 4
    assert "borrowed 8" in hl.lend_note(b) and "lends 12" in hl.lend_note(b)
    # Not before its window is full, and not after `lend --off`.
    assert hl.lender_use(_hold(16, 32.0, peak=1.5, lend=False, borrow=8,
                               covered=540.0)) is None  # fmt: skip
    off = {**b, "_late": {"lend": False}}
    assert hl.lender_use(off) is None
    head = _t(tmp_path, NOW)
    q = [(head, _new(8, 16.0))]
    assert hl.decide(q, head, [_hold(28, 64.0), b], False, NOW)[0] == "borrow"


def test_no_verdict_sequence_exceeds_the_memory_capacity(tmp_path, monkeypatch):
    """Lending and fill only move slots: across random queues and holds, what
    every verdict admits stays within CAPACITY_MEM_GB."""
    import random

    _capacity(monkeypatch, slots=44)
    monkeypatch.setattr(hl, "CAPACITY_MEM_GB", 320.0)
    rng = random.Random(20261209)
    seen: set = set()
    for trial in range(300):
        holds = []
        for _ in range(rng.randint(0, 5)):
            h = _hold(rng.choice([1, 4, 8, 16]), rng.choice([4.0, 30.0, 60.0]),
                      peak=rng.uniform(0, 8), borrow=rng.choice([0, 0, 4]),
                      host=rng.uniform(0, 20))  # fmt: skip
            h["_cpu"]["tree_lend"] = rng.uniform(0, 4)
            holds.append(h)
        if sum(float(h["mem"]) for h in holds) > 320.0:
            continue
        if sum(int(h["slots"]) for h in holds) > 44:
            continue
        queue = []
        for k in range(rng.randint(1, 5)):
            info = _new(
                rng.choice([1, 4, 8, 16]), rng.choice([4.0, 30.0, 100.0, 260.0])
            )
            info["fill"] = True
            age = rng.choice([1, 10, 20])
            queue.append((_t(tmp_path, NOW - age * MIN + k), info))
        queue.sort()
        for t, info in list(queue):
            verdict, _ = hl.decide(queue, t, holds, False, NOW)
            seen.add(verdict)
            if verdict is not None:
                queue.remove((t, info))
                holds.append({**_hold(info["slots"], info["mem"]),
                              "fill": verdict == "fill"})  # fmt: skip
        assert sum(float(h["mem"]) for h in holds) <= 320.0, trial
        booked = sum(int(h["slots"]) for h in holds)
        assert booked <= 44 + math.floor(hl.lend_fraction() * 44), trial
    assert {"fill", "borrow", "backfill", "head"} <= seen, seen


def test_status_names_each_lending_gate(tmp_path, monkeypatch):
    """The nash snapshot of 2026-12-09 14:36 (41 of 44 booked): 15 slots
    lendable, room 18 by cores, 14 by the cap, 6 by the host (36 cores)."""
    _capacity(monkeypatch, slots=44)
    holds = [
        _hold(8, 16.0, peak=7.469, lend=False, borrow=8, host=22.091),
        _hold(8, 48.0, peak=7.427, host=22.529),
        _hold(8, 16.0, peak=2.1, host=21.845),
        _hold(16, 110.0, peak=1.279, host=22.642),
        _hold(
            1,
            16.0,
            peak=1.004,
            age_s=60,
            covered=140.5,
            host=14.079,
            host_covered=140.5,
        ),
    ]
    lent = hl.lending(holds, NOW_S)
    assert lent["booked"] - lent["eff"] == 15
    assert hl.lend_rooms(lent) == {"cores": 18, "host": 6, "cap": 14}
