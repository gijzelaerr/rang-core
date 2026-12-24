# SPDX-License-Identifier: MIT
"""tools/check_all.py and the snel.check set-up fixes (research/speedup-tools.md)."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import sys
from pathlib import Path

import pytest
from snel import check

ROOT = Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location(
        "check_all", ROOT / "tools" / "check_all.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules["check_all"] = mod
    spec.loader.exec_module(mod)
    return mod


ca = _load()


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="a successful reader hides a source stream error",
)
def test_mirror_input_error_fails_check(tmp_path):
    import tarfile

    def feed(stream):
        # A source-side error between complete tar members. The reader can
        # consume the prefix successfully and has no list of expected files.
        with tarfile.open(fileobj=stream, mode="w|") as tar:
            tar.addfile(tarfile.TarInfo("first.py"))
            raise OSError("second source file unreadable")

    child = [
        sys.executable,
        "-c",
        "import sys, tarfile; print(tarfile.open(fileobj=sys.stdin.buffer, mode='r|').getnames())",
    ]
    status, output = ca._tee(
        child, tmp_path, dict(os.environ), io.StringIO(), feed=feed
    )
    assert status != 0, output


@pytest.mark.parametrize(
    "probe, reason, run, expected",
    [
        (77, "inputs absent: missing.ms", None, "SKIPPED (inputs absent: missing.ms)"),
        (77, "CASA unavailable", None, "SKIPPED (CASA unavailable)"),
        (1, "", None, "FAIL"),
        (0, "", 1, "FAIL"),
        (0, "", 0, "PASS"),
    ],
)
def test_c6w_report(monkeypatch, tmp_path, capsys, probe, reason, run, expected):
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(ca, "wsl_ready", lambda distro: True)
    result = ca.subprocess.CompletedProcess([], probe, (reason + "\n").encode())
    monkeypatch.setattr(ca.subprocess, "run", lambda *args, **kwargs: result)

    def tee(*args, **kwargs):
        assert run is not None
        return run, ""

    monkeypatch.setattr(ca, "_tee", tee)
    a = ca._parser().parse_args(["--slots", "2", "--log", str(tmp_path / "full.log")])
    log = io.StringIO()
    assert ca.c6w_leg(a, ROOT, log) == int(expected == "FAIL")
    assert capsys.readouterr().out == log.getvalue() == f"c6w: {expected}\n"
    script = tmp_path / "full.c6w.sh"
    assert script.exists() == (run is not None)
    if run is not None:
        text = script.read_text(encoding="utf-8")
        assert "for v in poldx polholdout" in text
        assert "examples/check_c6w.py run" in text


def test_c6w_off_for_quick_and_ci(monkeypatch):
    monkeypatch.delenv("CI", raising=False)
    log = io.StringIO()
    assert ca.c6w_leg(ca._parser().parse_args(["--quick"]), ROOT, log) == 0
    monkeypatch.setenv("CI", "true")
    assert ca.c6w_leg(ca._parser().parse_args([]), ROOT, log) == 0
    assert not log.getvalue()


UNC = r"\\wsl.localhost\Ubuntu\home\gijsm\Github\rang\outputs"


@pytest.mark.parametrize(
    ("given", "want"),
    [
        (UNC, UNC),  # already right
        (UNC[1:], UNC),  # Git Bash dropped one backslash
        ("/wsl.localhost/Ubuntu/home/gijsm/Github/rang/outputs", UNC),
        (r"\wsl$\Ubuntu\x", r"\\wsl$\Ubuntu\x"),
        ("//wsl.localhost/Ubuntu/x", "//wsl.localhost/Ubuntu/x"),  # valid as is
        (r"C:\rang\outputs", r"C:\rang\outputs"),
        ("/home/gijsm/Github/rang/outputs", "/home/gijsm/Github/rang/outputs"),
        ("/mnt/d/rang/outputs", "/mnt/d/rang/outputs"),
    ],
)
def test_repair_unc(given, want):
    assert check.repair_unc(given) == want


def test_archive_outputs_set_repaired_default_and_absent():
    env = {check.ARCHIVE_ENV: UNC}
    assert check.archive_outputs(env) == (UNC, "set")
    env = {check.ARCHIVE_ENV: UNC[1:]}
    assert check.archive_outputs(env) == (UNC, "repaired")
    absent = check.archive_outputs({}, default="X", exists=lambda p: False)
    assert absent == (None, None)
    present = check.archive_outputs({}, default="X", exists=lambda p: True)
    assert present == (("X", "default") if os.name == "nt" else (None, None))


def test_pytest_paths_limit_pytest():
    argv = {s[0]: s[3] for s in check.steps("py", ["tests/test_a.py"])}["pytest"]
    assert argv[-1] == "tests/test_a.py"
    if "-n" in argv:
        assert argv[argv.index("-n") + 1] == "1"
    full = {s[0]: s[3] for s in check.steps("py")}["pytest"]
    assert not any(a.startswith("tests/") for a in full)


VV = "rustc 1.100.1 (20ddd0171 2026-11-25)\ncommit-hash: aaaa\nrelease: 1.100.1\n"
OTHER = "rustc 1.99.1 (x 2026-08-27)\ncommit-hash: bbbb\nrelease: 1.99.1\n"


def _rustc_info(target: Path, *outputs: str) -> None:
    target.mkdir(parents=True, exist_ok=True)
    info = {"outputs": {str(i): {"stdout": o} for i, o in enumerate(outputs)}}
    (target / ".rustc_info.json").write_text(json.dumps(info), encoding="utf-8")


def test_stale_reason(tmp_path):
    t = tmp_path / "target"
    assert ca.stale_reason(t, VV) is None  # absent
    _rustc_info(t, "___.exe", VV)
    assert ca.stale_reason(t, VV) is None
    _rustc_info(t, OTHER, VV)  # both compilers seen: cargo keeps them apart
    assert ca.stale_reason(t, VV) is None
    _rustc_info(t, OTHER)
    assert "bbbb" in ca.stale_reason(t, VV)
    (t / ca.STAMP).write_text(VV, encoding="utf-8")  # the stamp wins
    assert ca.stale_reason(t, VV) is None
    (t / ca.STAMP).write_text(OTHER, encoding="utf-8")
    assert "bbbb != aaaa" in ca.stale_reason(t, VV)


def test_clear_stale_and_stamps(tmp_path):
    _rustc_info(tmp_path / "target", OTHER)
    _rustc_info(tmp_path / "core" / "py" / "target", VV)
    assert ca.clear_stale(tmp_path, VV, dry_run=True) == ["target"]
    assert (tmp_path / "target").exists()
    assert ca.clear_stale(tmp_path, VV) == ["target"]
    assert not (tmp_path / "target").exists()
    ca.write_stamps(tmp_path, VV)
    stamp = tmp_path / "core" / "py" / "target" / ca.STAMP
    assert stamp.read_text(encoding="utf-8") == VV


def _tree(tmp_path, files):
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def test_affected_tests_follow_the_diff(tmp_path):
    _tree(
        tmp_path,
        {
            "python/snel/__init__.py": "",
            "python/snel/cal_gain.py": "",
            "python/snel/formats/__init__.py": "",
            "python/snel/formats/caltable.py": "",
            "tests/test_mod.py": "from snel import cal_gain\n",
            "tests/test_dotted.py": "import snel.formats.caltable\n",
            "tests/test_core.py": "import snel.core as core\n",
            "tests/test_tool.py": 'ROOT / "tools" / "heavy_lock.py"\n',
            "tests/test_path.py": 'read("research/x.md")\n',
            "tests/test_d1_docs.py": "\n",
            "tests/test_other.py": "import numpy\n",
        },
    )

    def pick(*changed):
        return [Path(p).name for p in ca.affected_tests(tmp_path, list(changed))]

    assert pick("python/snel/cal_gain.py") == ["test_mod.py"]
    assert pick("python/snel/formats/caltable.py") == ["test_dotted.py"]
    assert pick("core/src/grid.rs") == ["test_core.py"]
    assert pick("tools/heavy_lock.py") == ["test_tool.py"]
    # A research note also selects the docs tests (the research index check).
    assert pick("research/x.md") == ["test_d1_docs.py", "test_path.py"]
    assert pick("docs/index.md") == ["test_d1_docs.py"]
    assert pick("tests/test_other.py") == ["test_other.py"]
    assert pick("CHANGELOG.md") == []


def test_affected_tests_follow_imports_through_modules(tmp_path):
    """Issue #429: a test is affected by a module it reaches only through
    another (run-hygiene, 2026-12-09: core_pipeline under core_cli), and a
    Rust change reaches every module that imports the extension."""
    _tree(
        tmp_path,
        {
            "python/snel/__init__.py": "",
            "python/snel/core_pipeline.py": "from snel import _core\n",
            "python/snel/core_cli.py": "from . import core_pipeline\n",
            "python/snel/unrelated.py": "import json\n",
            "tests/test_ninja_recipe.py": "from snel import core_cli\n",
            "tests/test_by_name.py": 'run(["python", "-m", "snel.core_cli"])\n',
            "tests/test_unrelated.py": "from snel import unrelated\n",
        },
    )

    def pick(*changed):
        return [Path(p).name for p in ca.affected_tests(tmp_path, list(changed))]

    want = ["test_by_name.py", "test_ninja_recipe.py"]
    assert pick("python/snel/core_pipeline.py") == want
    assert pick("core/src/lib.rs") == want
    assert pick("python/snel/unrelated.py") == ["test_unrelated.py"]
    # The package's __init__ runs before every module of it.
    assert pick("python/snel/__init__.py") == [*want, "test_unrelated.py"]


def test_the_linux_leg_takes_the_affected_linux_only_tests(tmp_path):
    _tree(
        tmp_path,
        {
            "python/snel/__init__.py": "",
            "python/snel/core_cli.py": "",
            "tests/test_ninja_recipe.py": (
                'from snel import core_cli\nshinobi = pytest.importorskip("shinobi")\n'
            ),
            "tests/test_posix.py": (
                "from snel import core_cli\n"
                'POSIX = pytest.mark.skipif(os.name != "posix", reason="POSIX")\n'
            ),
            "tests/test_proc.py": (
                'X = pytest.mark.skipif(\n    not Path("/proc").is_dir(), reason="p"\n)\n'
            ),
            "tests/test_windows.py": (
                "from snel import core_cli\n"
                'W = pytest.mark.skipif(sys.platform != "win32", reason="Job")\n'
            ),
        },
    )
    every = ["tests/test_ninja_recipe.py", "tests/test_posix.py", "tests/test_proc.py"]
    assert ca.linux_only_tests(tmp_path) == every
    changed = ["python/snel/core_cli.py"]
    assert ca.linux_leg_tests(tmp_path, changed) == every[:2]
    assert ca.linux_leg_tests(tmp_path, changed, "always") == every
    assert ca.linux_leg_tests(tmp_path, changed, "off") == []
    assert ca.linux_leg_tests(tmp_path, ["CHANGELOG.md"]) == []


def test_the_repository_linux_only_tests_are_found():
    """The files CI's Linux runner ran and its Windows runner skipped
    (run 48315282885, 2026-12-09)."""
    found = set(ca.linux_only_tests(ROOT))
    for name in (
        "c5_selfcal",
        "heavy_lock_lend_late",
        "heavy_lock_nice",
        "heavy_lock_tree",
        "ninja_recipe",
        "p9_selfcal_model",
        "pointing_sim",
        "run_speed_image_reuse",
        "selfcal_io",
        "spool",
        "w2_commands",
        "w4_8_docs",
        "core_response",  # the symlink fixture: Developer Mode on Windows
    ):
        assert f"tests/test_{name}.py" in found


def test_quick_runs_the_whole_suite():
    """Issue #429: --quick passes no --pytest-paths, so pytest runs every test
    file as CI does; only the two gpu steps are left out."""
    a = ca._parser().parse_args(["--quick"])
    assert ca.check_args(a, ROOT) == ["--skip", ",".join(ca.GPU_STEPS)]


def test_the_linux_script_mirrors_builds_and_runs():
    script = ca.linux_script(ROOT, ["tests/a.py"], 4)
    assert "tar -x -f - -C" in script  # the tree arrives on stdin
    assert "rsync -rlc --delete" in script  # by content: cargo sees a new mtime
    assert "flock 9" in script
    assert "maturin develop --release --locked" in script
    assert script.rstrip().endswith("-n 4 tests/a.py")
    extras = ca.ci_extras()
    assert "stimela-ninja" in extras.split(",")
    for extra in extras.split(","):
        assert f"--extra {extra}" in script


def test_wsl_path():
    assert ca.wsl_path(r"C:\Users\x\wt") == "/mnt/c/Users/x/wt"
    assert ca.wsl_path("D:/rang") == "/mnt/d/rang"
    assert ca.wsl_path("/home/x") == "/home/x"


def test_the_tree_stream_holds_the_worktrees_files(tmp_path):
    import io
    import subprocess
    import tarfile

    _tree(tmp_path, {"a.py": "x\n", "sub/b.txt": "y\n", "ignored.log": "z\n"})
    (tmp_path / ".gitignore").write_text("*.log\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    buf = io.BytesIO()
    ca.stream_tree(tmp_path, buf)
    buf.seek(0)
    with tarfile.open(fileobj=buf) as tar:
        assert sorted(tar.getnames()) == [".gitignore", "a.py", "sub/b.txt"]


def test_a_rust_change_adds_linux_clippy():
    """memlimit-71 (2026-12-03): `cfg!(target_os = "linux") || ...` is a
    constant assertion only on Linux, so only Linux's clippy refused it."""
    assert ca.touches_rust(["core/tests/gemclean_memlimit.rs"])
    assert ca.touches_rust(["Cargo.lock"])
    assert not ca.touches_rust(["python/snel/core_cli.py", "docs/x.md"])
    script = ca.linux_script(ROOT, [], 4, rust=True)
    assert "cargo clippy --locked --all-targets -q -- -D warnings" in script
    assert "--manifest-path core/Cargo.toml -- -D warnings" in script
    assert "-m pytest" not in script  # no Linux-only test affected
    assert "cargo clippy" not in ca.linux_script(ROOT, ["tests/a.py"], 4)


def test_a_missing_import_fails_the_linux_leg():
    lines = [
        "SKIPPED [4] tests/test_ninja_recipe.py:74: could not import 'shinobi'",
        "SKIPPED [1] tests/test_dask.py:9: no Slurm cluster answers here",
    ]
    assert ca.import_skips("\n".join(lines)) == lines[:1]


def test_the_lock_is_a_heavy_lock_helper():
    lock = ca.heavy_lock_script()
    assert lock.name == "heavy_lock.py" and lock.is_file()


def test_ci_pins_parse_the_workflow():
    """check_all's .venv and the pre-push check both read CI's ruff pin from
    tests.yml; a pin they fail to parse would let any ruff through."""
    pins = ca.ci_pins()
    assert set(pins) == {"ruff", "maturin"}
    spec = importlib.util.spec_from_file_location(
        "prepush_check", ROOT / "tools" / "prepush_check.py"
    )
    prepush = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(prepush)
    assert prepush.pinned_ruff() == pins["ruff"]
