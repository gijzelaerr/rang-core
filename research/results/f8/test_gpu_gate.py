"""gpu_gate.py on made-up lock statuses and process lists (nothing is started)."""

import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "gpu_gate", Path(__file__).with_name("gpu_gate.py")
)
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
FREE = "exclusive: free\nshared: 0/16 slots, 0/48 GB\nlending: 0 booked slots\n"
HOLD = (
    FREE.replace("0/16 slots, 0/48", "4/16 slots, 24/48") + "  4 slots 24 GB pid 1: x\n"
)


def test_waiting():
    assert g.waiting(FREE) is None
    assert g.waiting(HOLD) is None  # a shared hold without a queue is no obstacle
    assert g.waiting(FREE + "queue 1: 1-windows-2 (exclusive, waited 6 min)\n")
    assert g.waiting(HOLD + "queue 1: 1-windows-2 (1 slots 2 GB, waited 0 min)\n")
    assert g.waiting(FREE.replace("exclusive: free", "exclusive: held by pid 3"))
    for bad in ("", "Traceback", "exclusive: free\n", FREE + FREE):
        assert g.waiting(bad) == "lock status unreadable"


def test_p10():
    assert g.p10(["bash C:/x/timing_run.sh all", "python a.py"])
    git = '"C:\\Program Files\\Git\\bin\\..\\usr\\bin\\bash.exe" '
    assert g.p10([git + "research/x/timing_run.sh d-off1 d-on1"])
    assert g.p10(["C:/x/.venv/Scripts/python.exe C:/x/timing_arm.py D:/t b-on3"])
    assert g.p10([r'"C:\u\python.exe"  C:/x/timing_arm.py D:/t b-on3'])
    assert g.p10(["python a.py"]) is None
    assert g.p10(['python -c "print(1)  # timing_arm.py"']) is None
    assert g.p10([git + '-c "grep timing_run.sh log"']) is None
    assert g.p10(None)


def test_quiet():
    """Ten minutes of looks without P10 and without a gap, else the wait starts again."""
    why, st = g.quiet("P10", {"since": 0, "seen": 0}, 1000)
    assert why == "P10" and st is None
    why, st = g.quiet(None, None, 1000)
    assert why and st == {"since": 1000, "seen": 1000}
    for now in range(1120, 1600, 120):
        why, st = g.quiet(None, st, now)
        assert why, now
    why, st = g.quiet(None, st, 1600)
    assert why is None and st["since"] == 1000
    assert g.quiet(None, {"since": 0, "seen": 1000}, 1400)[
        0
    ]  # 400 s without a look: again
    assert g.quiet(None, {"since": 2000, "seen": 2000}, 1000)[0]  # a clock set back
    assert (
        g.quiet(g.p10(None), {"since": 0, "seen": 999}, 1000)[1] is None
    )  # unreadable


if __name__ == "__main__":
    test_waiting()
    test_p10()
    test_quiet()
    print("ok")


def test_critical_ignores_waiting_shared_tickets_only():
    shared = "exclusive: free\nshared: 8/16 slots, 30/48 GB\nqueue 1: x-windows-1 (8 slots 30 GB, waited 33 min)\n"
    excl = "exclusive: free\nshared: 8/16 slots, 30/48 GB\nqueue 1: x-windows-2 (exclusive, waited 3 min)\n"
    held = "exclusive: pid 5 timing\nshared: 0/16 slots, 0/48 GB\n"
    assert g.waiting(shared, critical=False) == "a ticket waits"
    assert g.waiting(shared, critical=True) is None
    assert g.waiting(excl, critical=True) == "a ticket waits"
    assert g.waiting(held, critical=True) == "an exclusive hold"
