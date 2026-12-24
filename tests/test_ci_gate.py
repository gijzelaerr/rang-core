# SPDX-License-Identifier: MIT
"""tools/ci_gate.py reads a head's tests run as green, red, pending or none (#526).

GitHub is replaced by a dict of canned `gh api` answers, so the test runs
offline; the canned runs are trimmed copies of profile-443's on 2026-12-14
(head 31bc42ad red on pytest windows-2025, head 1d7b147a green).
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location(
        "ci_gate", ROOT / "tools" / "ci_gate.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules["ci_gate"] = mod
    spec.loader.exec_module(mod)
    return mod


ci_gate = _load()

RED = "31bc42ad" + "0" * 32
GREEN = "1d7b147a" + "0" * 32
PENDING = "c500b31d" + "0" * 32
NORUN = "48c2930a" + "0" * 32
GREEN_JOBS = [
    {"name": "lint", "conclusion": "success"},
    {"name": "rust", "conclusion": "success"},
    {"name": "pytest ubuntu-24.04", "conclusion": "success"},
    {"name": "pytest windows-2025", "conclusion": "success"},
]


def _run(
    rid,
    sha,
    status,
    conclusion,
    path=ci_gate.WORKFLOW_PATH,
    created="2026-12-14T14:18:00Z",
):
    return {
        "id": rid,
        "head_sha": sha,
        "path": path,
        "status": status,
        "conclusion": conclusion,
        "created_at": created,
        "run_attempt": 1,
        "html_url": f"https://github.com/o/r/actions/runs/{rid}",
    }


ANSWERS = {
    "repos/o/r/commits/heads/profile-443": {"sha": GREEN},
    "repos/o/r/commits/31bc42ad": {"sha": RED},
    "repos/o/r/commits/heads/busy": {"sha": PENDING},
    "repos/o/r/commits/heads/stale": {"sha": NORUN},
    f"repos/o/r/actions/workflows/tests.yml/runs?head_sha={GREEN}&per_page=100": {
        "workflow_runs": [
            _run(2, GREEN, "completed", "success"),
            _run(3, GREEN, "completed", "failure", path=".github/workflows/docs.yml"),
        ]
    },
    f"repos/o/r/actions/workflows/tests.yml/runs?head_sha={RED}&per_page=100": {
        "workflow_runs": [_run(1, RED, "completed", "failure")]
    },
    "repos/o/r/actions/runs/1/jobs?per_page=100": {
        "jobs": [
            {"name": "lint", "conclusion": "success"},
            {"name": "rust", "conclusion": "success"},
            {"name": "pytest ubuntu-24.04", "conclusion": "success"},
            {"name": "pytest windows-2025", "conclusion": "failure"},
        ]
    },
    "repos/o/r/actions/runs/2/jobs?per_page=100": {"jobs": GREEN_JOBS},
    f"repos/o/r/actions/workflows/tests.yml/runs?head_sha={PENDING}&per_page=100": {
        "workflow_runs": [_run(4, PENDING, "in_progress", None)]
    },
    f"repos/o/r/actions/workflows/tests.yml/runs?head_sha={NORUN}&per_page=100": {
        "workflow_runs": []
    },
    # The filtered list leaves out queued runs; the unfiltered one has them.
    "repos/o/r/actions/workflows/tests.yml/runs?per_page=100": {
        "workflow_runs": [
            _run(5, NORUN, "completed", "cancelled"),
            _run(7, GREEN, "queued", None),
        ]
    },
}


@pytest.fixture
def fake_gh(monkeypatch):
    def gh_api(path):
        if path not in ANSWERS:
            raise ci_gate.GateError(f"gh api {path}: HTTP 404")
        return ANSWERS[path]

    monkeypatch.setattr(ci_gate, "gh_api", gh_api)


def test_states(fake_gh):
    got = {
        ref: ci_gate.check_head("o/r", ref)
        for ref in ("profile-443", "31bc42ad", "busy", "stale", "gone")
    }
    assert got["profile-443"]["state"] == "green"  # docs.yml's red is not this gate's
    assert got["profile-443"]["run_id"] == 2
    assert got["31bc42ad"]["state"] == "red"
    assert got["31bc42ad"]["failed_jobs"] == ["pytest windows-2025"]
    assert got["busy"]["state"] == "pending"
    assert got["stale"]["state"] == "none"
    assert got["gone"]["state"] == "missing"


def test_exit_codes(fake_gh, capsys):
    assert ci_gate.main(["--repo", "o/r", "profile-443"]) == 0
    assert "ci_gate: PASS (1/1 green)" in capsys.readouterr().out
    assert ci_gate.main(["--repo", "o/r", "profile-443", "31bc42ad"]) == 1
    out = capsys.readouterr().out
    assert "failed: pytest windows-2025" in out
    assert "ci_gate: FAIL (1/2 green)" in out


@pytest.mark.parametrize(
    "conclusion", ["skipped", "cancelled", "neutral", "failure", None]
)
def test_success_requires_windows_job(fake_gh, monkeypatch, capsys, conclusion):
    windows = next(j for j in GREEN_JOBS if j["name"] == "pytest windows-2025")
    monkeypatch.setitem(windows, "conclusion", conclusion)
    assert ci_gate.main(["--repo", "o/r", "profile-443"]) == 1
    out = capsys.readouterr().out
    assert "failed: pytest windows-2025" in out
    assert "ci_gate: FAIL (0/1 green)" in out


@pytest.mark.parametrize("missing", [j["name"] for j in GREEN_JOBS])
def test_missing_required_job(fake_gh, monkeypatch, missing):
    jobs = [j for j in GREEN_JOBS if j["name"] != missing]
    monkeypatch.setitem(
        ANSWERS, "repos/o/r/actions/runs/2/jobs?per_page=100", {"jobs": jobs}
    )
    result = ci_gate.check_head("o/r", "profile-443")
    assert result["state"] == "red"
    assert result["failed_jobs"] == [missing]


def test_failed_run_with_successful_jobs(fake_gh, monkeypatch):
    monkeypatch.setitem(
        ANSWERS, "repos/o/r/actions/runs/1/jobs?per_page=100", {"jobs": GREEN_JOBS}
    )
    assert ci_gate.check_head("o/r", "31bc42ad")["state"] == "red"


@pytest.mark.parametrize(
    ("message", "exit_code"),
    [
        ("HTTP 404", 1),
        ("gh: No commit found for SHA: heads/gone (HTTP 422)", 1),
        ("gh: Validation Failed (HTTP 422)", 2),
        ("connection failed", 2),
    ],
)
def test_head_lookup_error(monkeypatch, capsys, message, exit_code):
    def gh_api(path):
        raise ci_gate.GateError(message)

    monkeypatch.setattr(ci_gate, "gh_api", gh_api)
    assert ci_gate.main(["--repo", "o/r", "gone"]) == exit_code
    captured = capsys.readouterr()
    assert message in captured.err
    assert ("missing" in captured.out) == (exit_code == 1)


def test_latest_attempt_wins():
    runs = [
        _run(1, RED, "completed", "failure", created="2026-12-14T14:18:00Z"),
        _run(2, RED, "completed", "success", created="2026-12-14T15:00:00Z"),
    ]
    assert ci_gate.latest_tests_run(runs)["id"] == 2
    assert ci_gate.latest_tests_run([]) is None


def test_wait_for_a_run_to_appear(monkeypatch, capsys):
    """--wait waits for a just-pushed head's run to appear, then for it to pass."""
    sha = "b5517d3d" + "0" * 32
    runs = iter(
        [
            [],
            [_run(6, sha, "in_progress", None)],
            [_run(6, sha, "completed", "success")],
        ]
    )

    def gh_api(path):
        if path == "repos/o/r/commits/heads/new":
            return {"sha": sha}
        if "head_sha=" in path:
            return {"workflow_runs": next(runs)}
        if path == "repos/o/r/actions/runs/6/jobs?per_page=100":
            return {"jobs": GREEN_JOBS}
        return {"workflow_runs": []}

    monkeypatch.setattr(ci_gate, "gh_api", gh_api)
    monkeypatch.setattr(ci_gate.time, "sleep", lambda s: None)
    assert ci_gate.main(["--repo", "o/r", "--wait", "new"]) == 0
    assert "green    new" in capsys.readouterr().out
