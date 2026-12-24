# SPDX-License-Identifier: MIT
"""Is a branch head green on CI? Run before a hand-back and before a merge batch.

    python tools/ci_gate.py profile-443 beam-grid-130 1d7b147a
    python tools/ci_gate.py --wait profile-443        # wait for a pending run
    python tools/ci_gate.py --json a b c > gate.json

For each branch (or commit) it finds the head commit on GitHub and the latest
run of the `tests` workflow (.github/workflows/tests.yml) on that commit, and
prints one line per head:

    green    the workflow and all required jobs passed (lint, rust, pytest
             and the output-hash gate on ubuntu-24.04 and windows-2025)
    red      the workflow failed or a required job is missing or did not pass
             (read failures with `gh run view <id> --log-failed`)
    pending  the run is queued or in progress
    none     no run on that commit (not pushed, or cancelled by a later push)
    missing  no such branch or commit on GitHub

Exit 0 only when every head is green, 1 otherwise, 2 when GitHub cannot be
reached. A branch is not ready for hand-back, and not ready for a merge batch's
full check, until this says green for its head: #443 was handed back ten
minutes before its Windows job failed on `import resource` (issue #526).

It calls GitHub through `gh api`, so `gh` must be signed in (as for
`gh run list` in docs/agents/check-and-ci.md). Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time

WORKFLOW_PATH = ".github/workflows/tests.yml"
# Exact job names from tests.yml, including both pytest matrix entries.
REQUIRED_JOBS = ("lint", "rust", "pytest ubuntu-24.04", "pytest windows-2025")
NO_RUN_CONCLUSIONS = ("cancelled", "skipped", "stale")
SHA_RE = re.compile(r"^[0-9a-f]{7,40}$")


class GateError(RuntimeError):
    pass


def gh_api(path: str) -> object:
    try:
        out = subprocess.run(
            ["gh", "api", path],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
    except FileNotFoundError as exc:
        raise GateError("gh is not installed (https://cli.github.com)") from exc
    if out.returncode != 0:
        raise GateError(f"gh api {path}: {out.stderr.strip() or out.stdout.strip()}")
    return json.loads(out.stdout)


def default_repo() -> str:
    """owner/name from the origin remote's URL."""
    out = subprocess.run(
        ["git", "remote", "get-url", "origin"],
        capture_output=True,
        text=True,
        check=False,
    )
    m = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$", out.stdout.strip())
    if not m:
        raise GateError("cannot tell the GitHub repository from origin; pass --repo")
    return m.group(1)


def resolve_head(repo: str, ref: str) -> str:
    """Full SHA of a branch's head on GitHub, or of a (short) commit SHA."""
    if SHA_RE.match(ref):
        path = f"repos/{repo}/commits/{ref}"
    else:
        path = f"repos/{repo}/commits/heads/{ref}"
    return str(gh_api(path)["sha"])  # type: ignore[index]


def latest_tests_run(runs: list[dict]) -> dict | None:
    """The latest attempt of the newest tests.yml run among a commit's runs."""
    mine = [r for r in runs if r.get("path", "").split("@")[0] == WORKFLOW_PATH]
    if not mine:
        return None
    return max(mine, key=lambda r: (r.get("created_at", ""), r.get("run_attempt", 0)))


def commit_runs(repo: str, sha: str) -> list[dict]:
    """The tests.yml runs on one commit.

    GitHub's filtered run lists (head_sha=, branch=, status=) leave out a run
    that is still queued (seen 2026-12-14), so a head pushed minutes ago would
    read as `none`. When the filter finds nothing, the workflow's newest runs
    are scanned for the commit instead.
    """
    base = f"repos/{repo}/actions/workflows/tests.yml/runs"
    runs = gh_api(f"{base}?head_sha={sha}&per_page=100")["workflow_runs"]  # type: ignore[index]
    if not runs:
        recent = gh_api(f"{base}?per_page=100")["workflow_runs"]  # type: ignore[index]
        runs = [r for r in recent if r.get("head_sha") == sha]
    return runs


def classify(run: dict | None, jobs: list[dict]) -> tuple[str, list[str]]:
    """(state, failed job names) for one run; state is green/red/pending/none."""
    if run is None:
        return "none", []
    if run.get("status") != "completed":
        return "pending", []
    conclusion = run.get("conclusion")
    if conclusion in NO_RUN_CONCLUSIONS:
        return "none", []
    # A successful workflow can still have skipped or missing jobs.
    seen = set()
    failed = []
    for job in jobs:
        name = job["name"]
        seen.add(name)
        result = job.get("conclusion")
        if result == "success":
            continue
        if name in REQUIRED_JOBS or (
            conclusion != "success" and result not in ("skipped", "neutral", None)
        ):
            failed.append(name)
    failed.extend(name for name in REQUIRED_JOBS if name not in seen)
    if conclusion == "success" and not failed:
        return "green", []
    return "red", failed


def check_head(repo: str, ref: str) -> dict:
    try:
        sha = resolve_head(repo, ref)
    except GateError as exc:
        # The commits endpoint can also return 422 for an unknown ref.
        message = str(exc)
        if "HTTP 404" not in message and not (
            "HTTP 422" in message and "No commit found for SHA" in message
        ):
            raise
        print(f"ci_gate: {ref}: not found on GitHub ({exc})", file=sys.stderr)
        return {
            "ref": ref,
            "sha": "",
            "state": "missing",
            "failed_jobs": [],
            "run_id": None,
            "url": None,
        }
    runs = commit_runs(repo, sha)
    run = latest_tests_run(runs)
    jobs: list[dict] = []
    if (
        run
        and run.get("status") == "completed"
        and run.get("conclusion") not in NO_RUN_CONCLUSIONS
    ):
        jobs = gh_api(f"repos/{repo}/actions/runs/{run['id']}/jobs?per_page=100")[
            "jobs"
        ]  # type: ignore[index]
    state, failed = classify(run, jobs)
    return {
        "ref": ref,
        "sha": sha,
        "state": state,
        "failed_jobs": failed,
        "run_id": run["id"] if run else None,
        "url": run["html_url"] if run else None,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("refs", nargs="+", help="branch names or commit SHAs")
    ap.add_argument("--repo", help="owner/name (default: from the origin remote)")
    ap.add_argument(
        "--wait",
        action="store_true",
        help="wait while a run is pending (poll every --interval seconds)",
    )
    ap.add_argument("--interval", type=float, default=60.0)
    ap.add_argument(
        "--timeout", type=float, default=5400.0, help="give up waiting after this (s)"
    )
    ap.add_argument(
        "--grace",
        type=float,
        default=300.0,
        help="with --wait, wait this long (s) for a run to appear on a head that has none",
    )
    ap.add_argument("--json", action="store_true", help="print the results as JSON")
    args = ap.parse_args(argv)

    try:
        repo = args.repo or default_repo()
        start = time.monotonic()
        deadline = start + args.timeout
        while True:
            results = [check_head(repo, ref) for ref in args.refs]
            # A head pushed seconds ago has no run yet: wait for one too, for
            # up to --grace seconds.
            late = time.monotonic() - start > args.grace
            pending = [
                r
                for r in results
                if r["state"] == "pending"
                or (r["state"] == "none" and r["run_id"] is None and not late)
            ]
            if not (args.wait and pending) or time.monotonic() > deadline:
                break
            print(
                f"ci_gate: waiting for {', '.join(r['ref'] for r in pending)}",
                file=sys.stderr,
            )
            time.sleep(args.interval)
    except GateError as exc:
        print(f"ci_gate: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(results, indent=2))
    else:
        width = max(len(r["ref"]) for r in results)
        for r in results:
            line = f"{r['state']:<8} {r['ref']:<{width}} {r['sha'][:8]}"
            if r["url"]:
                line += f"  {r['url']}"
            if r["failed_jobs"]:
                line += f"  failed: {', '.join(r['failed_jobs'])}"
            print(line)
    green = all(r["state"] == "green" for r in results)
    if not args.json:
        n = sum(r["state"] == "green" for r in results)
        print(f"ci_gate: {'PASS' if green else 'FAIL'} ({n}/{len(results)} green)")
    return 0 if green else 1


if __name__ == "__main__":
    sys.exit(main())
