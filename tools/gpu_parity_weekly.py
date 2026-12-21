# SPDX-License-Identifier: MIT
"""The weekly GPU parity run on glacier (owner's approval 2026-12-10).

    python tools/gpu_parity_weekly.py [--dry-run] [--any-time] [--record JSON]

A Windows Task Scheduler task (`rang-gpu-parity-weekly`, Sundays 22:00,
docs/agents/gpu-parity.md) runs the main checkout's copy of this script.
Each run:

1. refreshes the job's own checkout, a detached worktree at
   `~/Worktrees/rang/gpu-parity-weekly`, to the current `origin/main`
   (created on the first run; build outputs, `.venv` and `core/target`, stay
   inside it);
2. makes sure its `.venv` exists, with that checkout's own
   `tools/check_all.py` (`ensure_venv`);
3. runs that checkout's `tools/gpu_parity.py --fixture ... --out
   <main>/outputs/gpu-parity`, which builds under the heavy lock (shared 4
   slots, 8 GB) and books the GPU through `~/.gpu/gpu_run.py run --owner
   snelkat` inside a 4-slot hold. No second lock or booking is taken here: an
   outer booking would hold the GPU through the build;
4. reads the JSON record and classifies the run (`classify`): **pass**,
   **parity** (a GPU test or the fixture comparison ran on an adapter and
   failed) or **infra** (no record, refresh, venv, build or booking failed,
   no adapter, fixture missing);
5. on **parity** only, files the failure on GitHub: a comment on the open
   issue titled `Weekly GPU parity failed` if there is one, else a new issue
   with that title on milestone v0.7.0, labels `kind: correctness` and
   `area: infrastructure`, holding the failing test names and the tests'
   output tail. If the list of open issues cannot be read, nothing is filed.

Everything is written to `<main>/outputs/gpu-parity/<date>.log`. Exit status:
0 pass, 1 parity failure, 2 infrastructure failure, 3 outside the window.
`--dry-run` changes nothing (no worktree, no build, no booking, no GitHub
write): it prints the plan and, with `--record`, what it would file for that
record. The run starts only from 21:00 to 06:00 local time (glacier's
window for GPU and exclusive runs) unless `--any-time` is given.
"""

import argparse
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

HOME = Path.home()
MAIN = HOME / "Github" / "rang"
WORKTREE = HOME / "Worktrees" / "rang" / "gpu-parity-weekly"
FIXTURE = HOME / ".cache" / "snel-notebook" / "outer_scans.zip"
FIXTURE_SHA256 = "d4dae56f7ad1bb4a49ab8c4a3846871d5b8ebb4b731ee958cb9f1baf3306144f"
TITLE = "Weekly GPU parity failed"
MILESTONE = "v0.7.0"
LABELS = ("kind: correctness", "area: infrastructure")
WINDOW = (21, 6)  # local hours: from 21:00, until 06:00
EXIT = {"pass": 0, "parity": 1, "infra": 2}


# --- decision logic (pure; tests/test_gpu_parity_weekly.py) -----------------


def classify(record):
    """(`pass` | `parity` | `infra`, reason, failing names) for a
    tools/gpu_parity.py record (a dict, or None when none was written).

    Only a test that ran on an adapter and failed, or the fixture
    comparison out of its bound, is `parity`; everything that stopped the
    tests from running is `infra`. Records written before the `failed`
    lists existed are read too."""
    if record is None:
        return "infra", "no record written", []
    if record.get("pass"):
        return "pass", "", []
    if record.get("error"):
        return "infra", str(record["error"]), []
    parts = record.get("parts") or {}
    if not parts:
        return "infra", f"booking failed (status {record.get('booked_status')})", []
    fixture = parts.get("fixture_f64", {})
    error = str(fixture.get("error", ""))
    if error.startswith("not run"):
        return "infra", f"no GPU adapter: {error}", []
    names = []
    rust = parts.get("rust_gpu_tests", {})
    if rust.get("status"):
        failed = rust.get("failed") or []
        summary = " ".join(rust.get("summary") or [])
        if failed or "FAILED" in summary:
            names += failed or ["Rust GPU tests (names not recorded)"]
    pytest = parts.get("pytest_x2_gpu", {})
    if pytest.get("status") == 1:  # pytest: 1 is "tests failed"
        names += pytest.get("failed") or ["tests/test_x2_gpu.py (names not recorded)"]
    if "f64_pass" in fixture and not fixture["f64_pass"]:
        names.append(
            "fixture_f64: f64 dirty {:.2e}, PSF {:.2e} of peak (bound {:.0e}), "
            "counters equal {}".format(
                fixture.get("f64_dirty", float("nan")),
                fixture.get("f64_psf", float("nan")),
                fixture.get("f64_bound", 1e-10),
                fixture.get("f64_counters_equal"),
            )
        )
    elif error and "FileNotFoundError" not in error:
        names.append(f"fixture_f64 raised {error}")
    if names:
        return "parity", "GPU and CPU disagree", names
    failing = sorted(k for k, p in parts.items() if p.get("status"))
    reason = f"parts {failing} failed without a test failure" if failing else ""
    return "infra", reason or f"booked status {record.get('booked_status')}", []


def issue_action(open_issues, title=TITLE):
    """`("comment", number)` for the first open issue titled `title`
    (exactly), else `("create", None)`. `open_issues` is `gh issue list
    --json number,title`'s list; None (the list could not be read) gives
    `("none", None)`: never open a second issue by mistake."""
    if open_issues is None:
        return "none", None
    for issue in open_issues:
        if issue.get("title") == title:
            return "comment", issue.get("number")
    return "create", None


def issue_body(record, names, log_path):
    """The issue or comment text: the failing tests and their output tail.
    Built from the record's test output only, never from the wrapper's log,
    whose GPU-booking lines name other users of the GPU."""
    lines = [
        (
            f"The weekly GPU parity run on {record.get('host', '?')} failed "
            f"({record.get('time_utc', '?')}, commit {record.get('commit', '?')})."
        ),
        "",
        f"Adapter: {record.get('adapter', '?')}",
        "",
        "Failing:",
        *[f"- `{n}`" for n in names],
    ]
    for key, part in (record.get("parts") or {}).items():
        tail = part.get("tail") or []
        if part.get("status") and tail:
            lines += [
                "",
                f"{key}, last {len(tail)} lines:",
                "",
                "```text",
                *tail,
                "```",
            ]
    lines += [
        "",
        (
            f"Log on the GPU host: `{log_path}` in the main checkout. Written by "
            "`tools/gpu_parity_weekly.py`; see docs/agents/gpu-parity.md."
        ),
    ]
    return "\n".join(lines) + "\n"


def in_window(hour, window=WINDOW):
    start, end = window
    return hour >= start or hour < end


# --- the run ----------------------------------------------------------------


class Log:
    """Print and append to the day's log."""

    def __init__(self, path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def echo(text):
        """Write to stdout when there is one; a character the console's
        code page lacks (cargo's output on cp1252, 2026-12-10) is replaced,
        never raised: the log file is UTF-8 and complete."""
        out = sys.stdout
        if out is None:
            return
        try:
            out.write(text)
        except UnicodeEncodeError:
            encoding = out.encoding or "ascii"
            out.write(text.encode(encoding, "replace").decode(encoding))
        out.flush()

    def __call__(self, text=""):
        stamped = f"[{datetime.now():%H:%M:%S}] {text}"
        self.echo(stamped + "\n")
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(stamped + "\n")

    def stream(self, argv, cwd, env=None):
        """Run `argv`, copying its output to the log as it comes."""
        self(f"$ {' '.join(map(str, argv))}  (in {cwd})")
        with open(self.path, "a", encoding="utf-8") as f:
            proc = subprocess.Popen(
                [str(a) for a in argv],
                cwd=cwd,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            for line in proc.stdout:
                self.echo(line)
                f.write(line)
                f.flush()
            return proc.wait()


def git(log, *args, cwd):
    return log.stream(["git", *args], cwd)


def refresh_worktree(log, main, worktree):
    """The job's detached worktree at the current origin/main. A worktree
    that cannot be moved is removed with `git worktree remove` (the only
    thing this script deletes) and made again."""
    if git(log, "fetch", "-q", "origin", cwd=main):
        return False
    if worktree.exists():
        if not git(
            log, "checkout", "-q", "--detach", "--force", "origin/main", cwd=worktree
        ):
            return True
        log("checkout failed; removing the job's worktree and making it again")
        if git(log, "worktree", "remove", "--force", str(worktree), cwd=main):
            return False
    worktree.parent.mkdir(parents=True, exist_ok=True)
    return not git(
        log, "worktree", "add", "-q", "--detach", str(worktree), "origin/main", cwd=main
    )


def ensure_venv(log, worktree):
    """The worktree's .venv through its own tools/check_all.py."""
    spec = importlib.util.spec_from_file_location(
        "check_all_job", worktree / "tools" / "check_all.py"
    )
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
        py = module.ensure_venv(worktree, module.ci_extras(worktree), False)
    except (Exception, SystemExit) as error:  # noqa: BLE001 - logged, infra
        log(f"venv: {error!r}")
        return False
    log(f"venv: {py}")
    return True


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def newest_record(out, before):
    """The record gpu_parity.py wrote in this run (newer than `before`)."""
    records = [
        p for p in out.glob("*.json")
        if not p.name.endswith(".inner.json") and p.stat().st_mtime >= before
    ]  # fmt: skip
    if not records:
        return None, None
    path = max(records, key=lambda p: p.stat().st_mtime)
    return path, json.loads(path.read_text(encoding="utf-8"))


def gh(log, *args, cwd):
    proc = subprocess.run(
        ["gh", *args], cwd=cwd, capture_output=True, text=True,
        encoding="utf-8", errors="replace", check=False,
    )  # fmt: skip
    if proc.returncode:
        log(f"gh {args[0]} {args[1]}: exit {proc.returncode}: {proc.stderr.strip()}")
        return None
    return proc.stdout


def open_issues(log, main):
    text = gh(
        log, "issue", "list", "--state", "open", "--search", f'"{TITLE}" in:title',
        "--json", "number,title", "--limit", "50", cwd=main,
    )  # fmt: skip
    try:
        return None if text is None else json.loads(text)
    except ValueError:
        return None


def file_failure(log, main, record, names, dry_run):
    action, number = issue_action(open_issues(log, main))
    body = issue_body(record, names, f"outputs/gpu-parity/{log.path.name}")
    if action == "none":
        log("could not list open issues: nothing filed")
        return
    if dry_run:
        log(f"dry run: would {action} {number or ''} with:\n{body}")
        return
    with tempfile.NamedTemporaryFile(
        "w", suffix=".md", delete=False, encoding="utf-8"
    ) as f:
        f.write(body)
    try:
        if action == "comment":
            out = gh(
                log, "issue", "comment", str(number), "--body-file", f.name, cwd=main
            )
        else:
            labels = [a for label in LABELS for a in ("--label", label)]
            out = gh(
                log, "issue", "create", "--title", TITLE, "--body-file", f.name,
                "--milestone", MILESTONE, *labels, cwd=main,
            )  # fmt: skip
        log(f"github: {action} {number or ''} -> {(out or 'failed').strip()}")
    finally:
        os.unlink(f.name)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="change nothing")
    parser.add_argument(
        "--any-time", action="store_true", help="ignore the 21-06 window"
    )
    parser.add_argument("--no-build", action="store_true", help="pass --no-build on")
    parser.add_argument("--record", type=Path, help="classify this record, run nothing")
    parser.add_argument("--main", type=Path, default=MAIN, help="the main checkout")
    parser.add_argument(
        "--worktree", type=Path, default=WORKTREE, help="the job's checkout"
    )
    parser.add_argument("--fixture", type=Path, default=FIXTURE, help="outer_scans.zip")
    args = parser.parse_args(argv)

    out = args.main / "outputs" / "gpu-parity"
    log = Log(out / f"{datetime.now():%Y-%m-%d}.log")
    log(f"gpu_parity_weekly: start{' (dry run)' if args.dry_run else ''}")
    if not (
        args.any_time or args.record or args.dry_run or in_window(datetime.now().hour)
    ):
        log(f"outside {WINDOW[0]:02d}:00-{WINDOW[1]:02d}:00: not run")
        return 3

    if args.record:
        record_path, record = args.record, json.loads(args.record.read_text("utf-8"))
    elif args.dry_run:
        log(f"would refresh {args.worktree} to origin/main, ensure its .venv, run")
        log(
            f"  {args.worktree / 'tools' / 'gpu_parity.py'} --fixture {args.fixture} --out {out}"
        )
        ok = args.fixture.is_file() and sha256(args.fixture) == FIXTURE_SHA256
        log(f"fixture {args.fixture}: {'verified' if ok else 'MISSING or wrong hash'}")
        log("gpu: " + subprocess.run(
            [sys.executable, str(HOME / ".gpu" / "gpu_run.py"), "status"],
            capture_output=True, text=True, check=False,
        ).stdout.strip().replace("\n", " | "))  # fmt: skip
        return 0
    else:
        record_path, record = None, None
        if not args.fixture.is_file() or sha256(args.fixture) != FIXTURE_SHA256:
            log(f"fixture {args.fixture} missing or wrong SHA256")
        elif not refresh_worktree(log, args.main, args.worktree):
            log("worktree refresh failed")
        elif ensure_venv(log, args.worktree):
            started = datetime.now().timestamp() - 1
            command = [
                sys.executable, args.worktree / "tools" / "gpu_parity.py",
                "--fixture", args.fixture, "--out", out,
            ]  # fmt: skip
            if args.no_build:
                command.append("--no-build")
            status = log.stream(command, args.worktree)
            log(f"gpu_parity.py exit {status}")
            record_path, record = newest_record(out, started)

    verdict, reason, names = classify(record)
    log(f"record: {record_path}")
    log(f"verdict: {verdict}{': ' + reason if reason else ''}")
    for name in names:
        log(f"  failing: {name}")
    if verdict == "parity":
        file_failure(log, args.main, record, names, args.dry_run or bool(args.record))
    log(f"gpu_parity_weekly: {verdict.upper()}")
    return EXIT[verdict]


if __name__ == "__main__":
    sys.exit(main())
