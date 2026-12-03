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


if __name__ == "__main__":
    test_waiting()
    test_p10()
    print("ok")
