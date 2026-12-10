# SPDX-License-Identifier: MIT
"""tools/gpu_parity_weekly.py's decision logic: which runs file an issue,
and whether to open one or comment on the open one."""

from __future__ import annotations

import importlib.util
import io
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location(
        "gpu_parity_weekly", ROOT / "tools" / "gpu_parity_weekly.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules["gpu_parity_weekly"] = mod
    spec.loader.exec_module(mod)
    return mod


w = _load()


def record(rust=0, pytest_status=0, fixture=None, **extra):
    """A gpu_parity.py record with an adapter and every part passing,
    changed by the arguments."""
    rust_part = {"status": rust, "verdict": "ran (RTX, Vulkan)", "summary": []}
    if rust:
        rust_part.update(
            verdict="failed (RTX)",
            summary=["test result: FAILED. 6 passed; 1 failed"],
            failed=["gpu::tests::grid_f64"],
            tail=["---- gpu::tests::grid_f64 stdout ----", "assertion failed"],
        )
    py_part = {"status": pytest_status, "summary": ["3 passed"]}
    if pytest_status == 1:
        py_part.update(
            summary=["1 failed, 2 passed"],
            failed=["tests/test_x2_gpu.py::test_f64"],
            tail=["FAILED tests/test_x2_gpu.py::test_f64 - assert"],
        )
    fix = fixture or {
        "status": 0,
        "f64_pass": True,
        "f64_dirty": 9e-16,
        "f64_psf": 9e-16,
    }
    out = {
        "time_utc": "20261213T200000Z",
        "host": "glacier",
        "commit": "abc",
        "adapter": "RTX 4070 Ti (Vulkan)",
        "booked_status": 0 if not (rust or pytest_status or fix["status"]) else 1,
        "parts": {
            "rust_gpu_tests": rust_part,
            "pytest_x2_gpu": py_part,
            "fixture_f64": fix,
        },
    }
    out["pass"] = out["booked_status"] == 0
    out.update(extra)
    return out


def test_pass():
    assert w.classify(record()) == ("pass", "", [])


@pytest.mark.parametrize(
    ("given", "why"),
    [
        (None, "no record"),
        ({"pass": False, "error": "build failed"}, "build failed"),
        ({"pass": False, "booked_status": 1}, "booking failed"),
        (
            record(fixture={"status": 1, "error": "not run: no adapter"}, rust=0),
            "no GPU adapter",
        ),
        (
            record(fixture={"status": 1, "error": "FileNotFoundError('fixture')"}),
            "without a test failure",
        ),
        (record(pytest_status=4), "without a test failure"),
    ],
)
def test_infrastructure_never_files(given, why):
    verdict, reason, names = w.classify(given)
    assert verdict == "infra"
    assert why in reason
    assert names == []


def test_no_adapter_wins_over_failing_tests():
    """Without an adapter RANG_REQUIRE_GPU=1 makes the tests fail: that is
    the host, not parity."""
    given = record(
        rust=1, pytest_status=1, fixture={"status": 1, "error": "not run: x"}
    )
    assert w.classify(given)[0] == "infra"


def test_parity_names_every_failing_test():
    bad = {
        "status": 1,
        "f64_pass": False,
        "f64_dirty": 3e-9,
        "f64_psf": 1e-16,
        "f64_bound": 1e-10,
        "f64_counters_equal": True,
    }
    verdict, _, names = w.classify(record(rust=1, pytest_status=1, fixture=bad))
    assert verdict == "parity"
    assert names[:2] == ["gpu::tests::grid_f64", "tests/test_x2_gpu.py::test_f64"]
    assert names[2].startswith("fixture_f64: f64 dirty 3.00e-09")


def test_old_record_without_names_is_still_parity():
    given = record(rust=1)
    del given["parts"]["rust_gpu_tests"]["failed"]
    verdict, _, names = w.classify(given)
    assert verdict == "parity"
    assert names == ["Rust GPU tests (names not recorded)"]


def test_fixture_exception_on_the_gpu_is_parity():
    given = record(fixture={"status": 1, "error": "RuntimeError('wgpu lost')"})
    verdict, _, names = w.classify(given)
    assert verdict == "parity"
    assert "RuntimeError" in names[0]


def test_issue_action():
    title = w.TITLE
    assert w.issue_action(None) == ("none", None)
    assert w.issue_action([]) == ("create", None)
    assert w.issue_action([{"number": 7, "title": title + " again"}]) == (
        "create",
        None,
    )
    issues = [{"number": 5, "title": "other"}, {"number": 9, "title": title}]
    assert w.issue_action(issues) == ("comment", 9)


def test_issue_body_holds_names_and_tails_only():
    given = record(rust=1, booked_log_tail=["gpu-run: someone-else waits"])
    _, _, names = w.classify(given)
    body = w.issue_body(given, names, "outputs/gpu-parity/2026-12-13.log")
    assert "`gpu::tests::grid_f64`" in body
    assert "assertion failed" in body
    assert "someone-else" not in body
    assert "commit abc" in body


@pytest.mark.parametrize(
    ("hour", "ok"),
    [
        (20, False),
        (21, True),
        (23, True),
        (0, True),
        (5, True),
        (6, False),
        (12, False),
    ],
)
def test_window(hour, ok):
    assert w.in_window(hour) is ok


def test_record_mode_never_writes_to_github(tmp_path, monkeypatch):
    """`--record` classifies and prints what it would file; gh is only read."""
    calls = []

    def fake_gh(log, *args, cwd):
        calls.append(args[:2])
        return json.dumps([]) if args[:2] == ("issue", "list") else ""

    monkeypatch.setattr(w, "gh", fake_gh)
    path = tmp_path / "r.json"
    path.write_text(json.dumps(record(rust=1)), encoding="utf-8")
    status = w.main(["--record", str(path), "--main", str(tmp_path)])
    assert status == 1
    assert calls == [("issue", "list")]
    log = next((tmp_path / "outputs" / "gpu-parity").glob("*.log")).read_text("utf-8")
    assert "dry run: would create" in log


def test_log_survives_a_console_without_the_character(tmp_path, monkeypatch):
    """The test run of 2026-12-10 died on cargo output that cp1252 cannot
    print; the log keeps the character, the console gets a replacement."""
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252"))
    log = w.Log(tmp_path / "x.log")
    code = "import sys; sys.stdout.buffer.write('a\\ufffd\\u2713b\\n'.encode())"
    assert log.stream([sys.executable, "-c", code], tmp_path) == 0
    log("done \u2713")
    assert "a\ufffd\u2713b" in (tmp_path / "x.log").read_text("utf-8")
    sys.stdout.flush()
    assert b"a??b" in raw.getvalue()
