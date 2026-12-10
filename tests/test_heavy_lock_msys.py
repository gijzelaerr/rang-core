# SPDX-License-Identifier: MIT
"""tools/heavy_lock.py measures jobs whose parent chain is broken
(research/lock-msys.md): Git Bash on Windows, orphans on Linux. Temporary lock
directories only; every Job Object is made in a subprocess, never in pytest."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "tools" / "heavy_lock.py"
spec = importlib.util.spec_from_file_location("heavy_lock_msys", HELPER)
hl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hl)

windows = pytest.mark.skipif(sys.platform != "win32", reason="Job Objects")
proc_only = pytest.mark.skipif(not Path("/proc/self/stat").exists(), reason="/proc")
# The base interpreter: a venv's python.exe is a launcher with its own pid.
EXE = getattr(sys, "_base_executable", None) or sys.executable

# Writes its pid, holds 200 MB and burns one core until the file `stop` exists.
BURNER = """import os, sys, time
from pathlib import Path
here = Path(sys.argv[1])
x = bytearray(os.urandom(1 << 20)) * 200
(here / "pid.tmp").write_text(str(os.getpid()))
os.replace(here / "pid.tmp", here / "pid")
end = time.time() + 60
while time.time() < end and not (here / "stop").exists():
    sum(range(20000))
"""


def git_bash() -> str:
    """Git Bash by path: a bare ``bash`` may be WSL's launcher in System32."""
    git = shutil.which("git")
    for p in Path(git).resolve().parents if git else ():
        if (p / "bin" / "bash.exe").exists() and (p / "usr" / "bin").exists():
            return str(p / "bin" / "bash.exe")
    pytest.skip("no Git Bash")


def _env(tmp_path: Path) -> dict:
    env = dict(os.environ, RANG_HEAVY_LOCK=str(tmp_path / "heavy"))
    for name in ("RANG_HEAVY_LOCK_HELD", "RANG_HEAVY_NICE"):
        env.pop(name, None)
    return env


def _wait(path: Path, p: subprocess.Popen | None, seconds: float = 60.0) -> int:
    """The pid in `path` once it is there. On Windows a read can meet the
    file while its writer replaces or still holds it (PermissionError, or an
    empty read; issue #444): that is not yet there, so read again."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            return int(path.read_text())
        except (FileNotFoundError, PermissionError, ValueError):
            pass
        assert p is None or p.poll() is None, "the job ended early"
        time.sleep(0.1)
    raise AssertionError(f"{path} did not appear")


def _burner_cpu(pid: int) -> float | None:
    """The burner's own CPU seconds."""
    if sys.platform == "win32":
        return hl._win_cpu(pid)
    return (hl.process_table() or {}).get(pid, (0, None))[1]


def _counts_the_burner(holders: list[int], burner: int, tries: int = 5) -> None:
    """Each hold's tree figure counts the burner below it: at least half the
    cores the burner itself used over the same window.

    Relative to the burner, not an absolute figure (issue #444: `> 0.4`
    cores failed at 0.37 on a loaded runner, where the burner got no more):
    a hold that does not see the burner reads about 0 at any load, one that
    does reads what the burner got. A sample where the burner got under a
    tenth of a core cannot tell the two apart, so the measurement (not the
    test) is repeated, up to `tries` times."""
    seen = []
    for _ in range(tries):
        w0, b0 = time.monotonic(), _burner_cpu(burner)
        cores = hl.tree_cores(holders, 2.0)
        w1, b1 = time.monotonic(), _burner_cpu(burner)
        assert b0 is not None and b1 is not None, "the burner is not readable"
        own = (b1 - b0) / (w1 - w0)
        seen.append((own, cores))
        if own >= 0.1 and all(c is not None and c >= 0.5 * own for c in cores.values()):
            return
    raise AssertionError(f"(burner cores, tree cores) per sample: {seen}")


def _helper(*args: str) -> list[str]:
    return [EXE, str(HELPER), "run", "--poll", "0.2", *args]


def _exec_chain(tmp_path: Path) -> list[str]:
    """Git Bash, a script that ``exec``s another, and the burner below it."""
    (tmp_path / "burn.py").write_text(BURNER)
    here, exe = tmp_path.as_posix(), Path(EXE).as_posix()
    (tmp_path / "inner.sh").write_text(
        f"'{exe}' '{here}/burn.py' '{here}'\ntrue\n", newline="\n"
    )
    (tmp_path / "middle.sh").write_text(f"exec bash '{here}/inner.sh'\n", newline="\n")
    (tmp_path / "outer.sh").write_text(f"bash '{here}/middle.sh'\ntrue\n", newline="\n")
    return [git_bash(), f"{here}/outer.sh"]


@windows
@pytest.mark.parametrize(
    "mode", [["--slots", "2", "--mem", "1"], ["--slots", "2", "--no-lend"], []]
)
def test_status_figures_see_a_job_below_git_bash(tmp_path, mode):
    chain = _exec_chain(tmp_path)
    p = subprocess.Popen(_helper(*mode, "--", *chain), env=_env(tmp_path))
    try:
        burner = _wait(tmp_path / "pid", p)
        job = hl.open_job(p.pid)
        assert job is not None and not hl.walk_only(p.pid)
        assert {p.pid, burner} <= (job.pids() or set())
        job.close()
        _counts_the_burner([p.pid], burner)
        assert hl.tree_rss([p.pid])[p.pid] > 200e6
        # Why the job is needed: the parent walk does not reach the burner.
        shell = {q: (v[0], 0.0) for q, v in hl._win_snapshot().items()}
        assert burner not in hl._tree(shell, p.pid)
    finally:
        (tmp_path / "stop").touch()
        rc = p.wait(60)
    assert rc == 0


PROBE = """import importlib.util, json, subprocess, sys
spec = importlib.util.spec_from_file_location("hl", sys.argv[1])
hl = importlib.util.module_from_spec(spec); spec.loader.exec_module(hl)
m = hl.Meter()
again = hl.Meter()  # a second one in the same process reads the same job
t0 = m._tree_cpu()
subprocess.run(sys.argv[2:], check=True)
t1, t2 = m._tree_cpu(), again._tree_cpu()
m.sample()
print(json.dumps({"cpu": t1 - t0, "again": t2 - t0, "rec": m.record()}))
"""


@windows
def test_meter_counts_exited_programs_of_git_bash(tmp_path):
    here = tmp_path.as_posix()
    (tmp_path / "one.py").write_text(
        "import time\nt = time.process_time()\n"
        "while time.process_time() - t < 1.0:\n    pass\n"
    )
    (tmp_path / "one.sh").write_text(
        f"'{Path(EXE).as_posix()}' '{here}/one.py'\ntrue\n", newline="\n"
    )
    out = subprocess.run(
        [
            EXE,
            "-c",
            PROBE,
            str(HELPER),
            git_bash(),
            "-c",
            f"bash '{here}/one.sh'; true",
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got["cpu"] >= 0.8 and got["again"] >= 0.8, got
    assert got["rec"]["blind"] is None and got["rec"]["job"] == hl.JOB_MARK


@windows
def test_a_run_inside_a_run_is_measured_by_both(tmp_path):
    """Two holds on two lock directories, the second below the first."""
    inner = _helper("--slots", "1", "--mem", "1", "--", *_exec_chain(tmp_path))
    (tmp_path / "in.py").write_text(
        "import os, subprocess, sys\n"
        "os.environ.pop('RANG_HEAVY_LOCK_HELD')\n"
        f"os.environ['RANG_HEAVY_LOCK'] = {str(tmp_path / 'second')!r}\n"
        f"p = subprocess.Popen({inner!r})\n"
        f"open({str(tmp_path / 'inner.pid')!r}, 'w').write(str(p.pid))\n"
        "sys.exit(p.wait())\n"
    )
    p = subprocess.Popen(
        _helper("--slots", "1", "--mem", "1", "--", EXE, str(tmp_path / "in.py")),
        env=_env(tmp_path),
    )
    try:
        burner = _wait(tmp_path / "pid", p)
        second = _wait(tmp_path / "inner.pid", p)
        for holder in (p.pid, second):
            job = hl.open_job(holder)
            assert job is not None and burner in (job.pids() or set())
            job.close()
        _counts_the_burner([p.pid, second], burner)
    finally:
        (tmp_path / "stop").touch()
        rc = p.wait(60)
    assert rc == 0


@windows
def test_a_process_left_behind_outlives_run(tmp_path):
    """No kill-on-close: what the job leaves running keeps running."""
    (tmp_path / "burn.py").write_text(BURNER)
    leave = (
        "import subprocess\n"
        f"subprocess.Popen([{EXE!r}, {str(tmp_path / 'burn.py')!r}, "
        f"{str(tmp_path)!r}], stdin=-3, stdout=-3, stderr=-3)\n"
    )
    r = subprocess.run(
        _helper("--slots", "1", "--mem", "1", "--", EXE, "-c", leave),
        env=_env(tmp_path),
        timeout=60,
        check=False,
    )
    try:
        assert r.returncode == 0
        left = _wait(tmp_path / "pid", None, 30.0)
        time.sleep(0.5)
        assert hl.pid_alive(left)
    finally:
        (tmp_path / "stop").touch()


@windows
def test_without_a_job_the_hold_says_so_and_is_blind(monkeypatch, capsys):
    def no_job():
        raise OSError("AssignProcessToJobObject failed (error 5)")

    monkeypatch.setattr(hl, "_WinJob", no_job)
    m = hl.Meter()
    assert "no Job Object" in capsys.readouterr().err
    m.sample()
    assert m.record()["blind"] and m.record()["tree_peak"] is None


def _lender(**cpu) -> dict:
    rec = {"tree_peak": 0.0, "tree_covered_s": 600.0, "blind": None, **cpu}
    return {"slots": 8, "mem": 1, "pid": 1, "lend": True, "_cpu": rec}


def test_an_older_windows_measurement_does_not_lend():
    assert hl.lender_use(_lender(system="windows")) is None
    assert "older copy" in hl.lend_note(_lender(system="windows"))
    assert hl.lender_use(_lender(system="windows", job=hl.JOB_MARK)) == 2
    assert hl.lender_use(_lender(system="linux")) == 2


def _meter(monkeypatch, readings: list) -> hl.Meter:
    """A Meter that makes no job and takes its tree readings from a list."""
    m = hl.Meter.__new__(hl.Meter)
    m.tree, m.host, m.cores, m.blind, m.job = [], [], 0, None, None
    m.tree_ok, m.root = True, os.getpid()
    monkeypatch.setattr(m, "_tree_cpu", lambda: readings.pop(0))
    return m


def test_a_missing_reading_restarts_the_window(monkeypatch):
    m = _meter(monkeypatch, [1.0] * 40 + [None])
    for i in range(40):
        m.sample(now=20.0 * i)
    assert hl.lender_use(_lender(**{**m.record(), "system": "linux"})) == 2
    m.sample(now=800.0)
    rec = {**m.record(), "system": "linux"}
    assert rec["tree_peak"] is None
    assert hl.lender_use(_lender(**rec)) is None


def test_cpu_of_a_process_that_left_the_tree_is_kept(monkeypatch):
    m = _meter(monkeypatch, [0.0, 20.0, 1.0, 21.0])  # an orphan's 20 s, then gone
    for i in range(4):
        m.sample(now=20.0 * i)
    assert [c for _, c in m.tree] == [0.0, 20.0, 20.0, 40.0]


@proc_only
def test_an_orphan_in_the_jobs_process_group_is_counted(tmp_path):
    """The command's shell leaves a burner whose own parent has exited."""
    (tmp_path / "burn.py").write_text(BURNER)
    job = f"('{EXE}' '{tmp_path}/burn.py' '{tmp_path}' &); "
    job += f"while [ ! -e '{tmp_path}/stop' ]; do sleep 0.2; done"
    p = subprocess.Popen(
        _helper("--slots", "1", "--mem", "1", "--", "sh", "-c", job),
        env=_env(tmp_path),
    )
    try:
        burner = _wait(tmp_path / "pid", p)
        table = hl.process_table([p.pid])
        assert burner not in hl._tree(table, p.pid)
        assert burner in hl._job_tree(table, p.pid)
        _counts_the_burner([p.pid], burner)
        # The tree's CPU seconds include the burner's: at least 0.8 of what
        # the burner used meanwhile, not a fixed 0.8 s, which needs 0.4 of a
        # core over the 2 s and so fails on a loaded host (issue #444); the
        # reading repeats when the burner got under 0.1 s.
        for _ in range(5):
            a, b0 = hl._proc_tree_cpu(p.pid), _burner_cpu(burner)
            time.sleep(1.0)
            b, b1 = hl._proc_tree_cpu(p.pid), _burner_cpu(burner)
            if b1 - b0 >= 0.1:
                break
        assert b[0] - a[0] >= 0.8 * (b1 - b0) and b1 - b0 >= 0.1, (a, b, b0, b1)
        assert hl.tree_rss([p.pid])[p.pid] > 200e6
    finally:
        (tmp_path / "stop").touch()
        rc = p.wait(60)
    assert rc == 0


# --- the command's program on Windows (issue #373) ---------------------------

WSL_BASH = r"C:\WINDOWS\system32\bash.EXE"
GIT_BASH = r"C:\Program Files\Git\usr\bin\bash.EXE"


def _which(table: dict, seen: list | None = None):
    def which(cmd, path=None):
        if seen is not None:
            seen.append((cmd, path))
        return table.get(cmd)

    return which


def test_resolve_child_leaves_posix_alone():
    cmd = ["bash", "-c", "true"]
    assert hl.resolve_child(cmd, platform="linux", which=_which({})) == cmd


def test_resolve_child_uses_the_callers_path():
    seen: list = []
    env = {"PATH": r"C:\Program Files\Git\usr\bin;C:\WINDOWS\system32"}
    got = hl.resolve_child(
        ["bash", "C:/x/qs.sh", "a b"],
        cwd=r"C:\w",
        environ=env,
        platform="win32",
        which=_which({"bash": GIT_BASH}, seen),
    )
    assert got == [GIT_BASH, "C:/x/qs.sh", "a b"]
    assert seen == [("bash", env["PATH"])]


def test_resolve_child_refuses_wsl_bash_from_git_bash():
    env = {"MSYSTEM": "UCRT64", "SystemRoot": r"C:\WINDOWS", "PATH": "p"}
    which = _which({"bash": WSL_BASH, "wsl": r"C:\WINDOWS\system32\wsl.EXE"})
    with pytest.raises(hl.ChildNotFound, match="WSL's launcher"):
        hl.resolve_child(["bash", "x.sh"], r"C:\w", env, "win32", which)
    # The WindowsApps alias too.
    env2 = {**env, "LOCALAPPDATA": r"C:\Users\u\AppData\Local"}
    alias = r"c:\users\u\appdata\local\microsoft\windowsapps\bash.exe"
    with pytest.raises(hl.ChildNotFound):
        hl.resolve_child(["bash"], r"C:\w", env2, "win32", _which({"bash": alias}))
    # wsl itself, and WSL's bash from PowerShell or cmd (no MSYSTEM), run.
    assert hl.resolve_child(["wsl", "--", "bash"], r"C:\w", env, "win32", which)[0]
    no_msys = {k: v for k, v in env.items() if k != "MSYSTEM"}
    assert hl.resolve_child(["bash"], r"C:\w", no_msys, "win32", which) == [WSL_BASH]


def test_resolve_child_makes_a_relative_program_absolute():
    seen: list = []
    joined = r"C:\w\.venv/Scripts/python.exe"
    got = hl.resolve_child(
        [".venv/Scripts/python.exe", "-m", "pytest"],
        cwd=r"C:\w",
        environ={"PATH": ""},
        platform="win32",
        which=_which({joined: joined}, seen),
    )
    assert got == [r"C:\w\.venv\Scripts\python.exe", "-m", "pytest"]
    assert seen == [(joined, None)]


def test_resolve_child_reports_a_missing_program():
    for cmd in (["no-such-program"], ["bin/no-such-program.exe"]):
        with pytest.raises(hl.ChildNotFound):
            hl.resolve_child(cmd, r"C:\w", {"PATH": ""}, "win32", _which({}))


def test_a_missing_program_takes_no_place_in_the_queue(tmp_path, monkeypatch, capsys):
    d = tmp_path / "heavy"
    monkeypatch.setenv("RANG_HEAVY_LOCK", str(d))
    monkeypatch.delenv("RANG_HEAVY_LOCK_HELD", raising=False)
    # The Windows resolver on any host (patching sys.platform breaks
    # shutil.which off Windows): nothing is found.
    real = hl.resolve_child

    def windows_resolve(command):
        return real(command, platform="win32", which=lambda *a, **k: None)

    monkeypatch.setattr(hl, "resolve_child", windows_resolve)
    rc = hl.run(["no-such-program-373"], 0.05, slots=1, mem=1.0)
    assert rc == 127 and "not on PATH" in capsys.readouterr().err
    assert not tmp_path.joinpath("heavy").exists()
    assert not any(p.exists() for p in (hl.queue_dir(d), hl.slots_dir(d)))


@windows
def test_run_starts_a_relative_venv_python(tmp_path):
    subprocess.run(
        [EXE, "-m", "venv", "--without-pip", str(tmp_path / ".venv")], check=True
    )
    out = subprocess.run(
        _helper(
            "--slots",
            "1",
            "--mem",
            "1",
            "--",
            ".venv/Scripts/python.exe",
            "-c",
            "print(373)",
        ),
        check=False,
        cwd=tmp_path,
        env=_env(tmp_path),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "373"


@windows
def test_run_starts_git_bash_for_a_bare_bash_under_git_bash(tmp_path):
    gb = Path(git_bash())
    env = _env(tmp_path)
    env["MSYSTEM"] = "UCRT64"
    env["PATH"] = os.pathsep.join([str(gb.parent), env.get("PATH", "")])
    out = subprocess.run(
        _helper("--slots", "1", "--mem", "1", "--", "bash", "-c", "uname -s"),
        check=False,
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert out.returncode == 0, out.stderr
    assert not out.stdout.startswith("Linux"), out.stdout
