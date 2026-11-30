# SPDX-License-Identifier: MIT
"""tools/heavy_lock.py: a hold lasts as long as its job's process tree
(research/lock-lend.md, 2026-11-30).

On nash a borrower's ``heavy_lock.py run`` was killed while its rang-core
calibrate child ran on for about 25 minutes outside any hold: ``run`` died at
SIGTERM, its slot file was swept as a dead pid, and the tree was left running.
``run`` now forwards SIGTERM/SIGINT/SIGHUP to the command's process group and
releases the hold only once the group is empty. POSIX only; every test uses a
lock directory under tmp_path.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HL = ROOT / "tools" / "heavy_lock.py"

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX process groups")

# The job: a root that starts one grandchild and waits for it. Both write
# their pids; with "ignore" the grandchild ignores SIGTERM.
JOB = r"""
import os, subprocess, sys
out, mode = sys.argv[1], sys.argv[2]
code = (
    "import os, signal, sys, time\n"
    + ("signal.signal(signal.SIGTERM, signal.SIG_IGN)\n" if mode == "ignore" else "")
    + "open(sys.argv[1] + '.grand', 'w').write(str(os.getpid()))\n"
    + "time.sleep(120)\n"
)
g = subprocess.Popen([sys.executable, "-c", code, out])
open(out + ".root", "w").write(str(os.getpid()))
g.wait()
"""


def _alive(pid: int) -> bool:
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        return True
    return stat.rsplit(")", 1)[-1].split()[0] != "Z"


def _wait_for(cond, timeout=20.0) -> None:
    deadline = time.monotonic() + timeout
    while not cond():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.05)


def _start(tmp_path: Path, mode: str, nohup: bool = False):
    env = {k: v for k, v in os.environ.items() if not k.startswith("RANG_HEAVY")}
    env.update(RANG_HEAVY_LOCK=str(tmp_path / "heavy"), RANG_HEAVY_SLOTS="4",
               RANG_HEAVY_MEM_GB="8")  # fmt: skip
    out = tmp_path / "job"
    run = subprocess.Popen(
        ["nohup"] * nohup + [sys.executable, str(HL), "run", "--slots", "1", "--mem", "1", "--poll",
         "0.2", "--", sys.executable, "-c", JOB, str(out), mode],
        env=env, stderr=subprocess.PIPE, text=True,
    )  # fmt: skip
    grand, root = Path(f"{out}.grand"), Path(f"{out}.root")
    _wait_for(lambda: grand.exists() and root.exists() and root.read_text())
    _wait_for(lambda: grand.read_text() != "")
    slots = tmp_path / "heavy-slots"
    assert len(list(slots.glob("*.json"))) == 1
    return run, int(root.read_text()), int(grand.read_text()), slots


def _cleanup(*pids: int) -> None:
    for pid in pids:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


def test_sigterm_to_run_stops_the_whole_tree_before_the_hold_goes(tmp_path):
    run, root, grand, slots = _start(tmp_path, "plain")
    try:
        run.send_signal(signal.SIGTERM)
        run.wait(timeout=20)
        assert not _alive(grand) and not _alive(root)
        assert list(slots.glob("*.json")) == []  # released, after the tree
    finally:
        _cleanup(run.pid, root, grand)


def test_hold_is_kept_while_a_process_of_the_job_ignores_sigterm(tmp_path):
    run, root, grand, slots = _start(tmp_path, "ignore")
    try:
        run.send_signal(signal.SIGTERM)
        _wait_for(lambda: not _alive(root))
        time.sleep(1.0)
        assert _alive(grand) and run.poll() is None
        assert len(list(slots.glob("*.json"))) == 1  # the tree still holds it
        run.send_signal(signal.SIGTERM)  # a second signal: SIGKILL to the group
        run.wait(timeout=20)
        assert not _alive(grand)
        assert list(slots.glob("*.json")) == []
        assert "keeping the hold" in run.stderr.read()
    finally:
        _cleanup(run.pid, root, grand)


def test_a_killed_root_takes_its_children_with_it(tmp_path):
    """The OOM killer or a kill of the command alone: the rest of the group
    gets SIGTERM and the hold lasts until it has gone."""
    run, root, grand, slots = _start(tmp_path, "plain")
    try:
        os.kill(root, signal.SIGKILL)
        assert run.wait(timeout=20) == (-signal.SIGKILL) & 0xFF  # sys.exit(-9)
        assert not _alive(grand)
        assert list(slots.glob("*.json")) == []
    finally:
        _cleanup(run.pid, root, grand)


def test_a_clean_exit_releases_after_the_leftover_grace(tmp_path, capsys):
    spec = __import__("importlib.util").util.spec_from_file_location("hl_tree", HL)
    hl = __import__("importlib.util").util.module_from_spec(spec)
    spec.loader.exec_module(hl)
    pidfile = tmp_path / "left"
    t0 = time.monotonic()
    rc = hl.held_call(
        ["sh", "-c", f"sleep 60 & echo $! > {pidfile}"], dict(os.environ), 0.5
    )
    assert rc == 0 and time.monotonic() - t0 < 10
    left = int(pidfile.read_text())
    try:
        assert _alive(left)  # left alone, with a warning
        assert "left running in process group" in capsys.readouterr().err
    finally:
        _cleanup(left)


def test_an_ignored_sighup_stays_ignored(tmp_path):
    """Under nohup a hangup must not reach the job, and must not count as a
    first signal (which would turn the next SIGTERM into SIGKILL)."""
    run, root, grand, slots = _start(tmp_path, "ignore", nohup=True)
    try:
        run.send_signal(signal.SIGHUP)
        time.sleep(1.0)
        assert run.poll() is None and _alive(root) and _alive(grand)
        run.send_signal(signal.SIGTERM)  # the first: SIGTERM, which grand ignores
        _wait_for(lambda: not _alive(root))
        time.sleep(1.0)
        assert _alive(grand) and run.poll() is None
        assert len(list(slots.glob("*.json"))) == 1
    finally:
        _cleanup(run.pid, root, grand)
        run.wait(timeout=20)
