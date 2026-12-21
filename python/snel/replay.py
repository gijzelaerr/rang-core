# SPDX-License-Identifier: MIT
"""`snel replay RECEIPT`: rerun the command a receipt records and say
whether it gives the same outputs (issue #391).

Three steps, each reported:

1. **environment:** the recorded snelkat version, extension SHA-256,
   commit, library versions, SIMD levels, platform and `SNEL_*` variables
   against the current ones. A difference is listed, not refused: results
   are byte-identical across SIMD levels and often across versions.
2. **inputs:** each recorded input is checked where it is (or at the path
   `--input RECORDED=PATH` gives). A file must have the recorded SHA-256. A
   directory is recorded by its sizes and mtimes (`listing_sha256`), which a
   copy never matches, so a directory with the recorded file count and bytes
   but another listing is reported as `unverified`, not changed. An input
   the command modified (the MS of a pipeline command) is gone from its
   path: its state before the command must be given with `--input`.
3. **rerun** (unless `--check`): directory inputs, modified inputs and the
   outputs' places are copied or mapped into `--into DIR/work`, keeping
   their layout relative to the receipt's `cwd`; files read in place stay
   where they are. The command runs there with the recorded `SNEL_*`
   variables and writes its own receipt to `DIR/replay.snel-receipt.json`.
   Each recorded output is then compared: a file by the receipt's SHA-256;
   a directory by the receipt's `tree_sha256` and, when it differs or the
   receipt holds only a listing, file by file against the original output,
   if it is still on disk. In that comparison, run times are not results:
   a timestamp in a file name (`20261215T025327Z`) is ignored, JSON is
   compared without its time, process and duration keys and with the two
   roots replaced by one placeholder, and logs, `table.lock` and the
   `receipts/` folder are not compared.

The verdict is `reproduced` (exit 0), `differs` (exit 1, with the files),
`inputs changed` (exit 3) or `not compared` (exit 1: outputs without a hash
or an original to compare with). The report is printed and written to
`DIR/replay.json`.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import legacy

REPORT_SCHEMA = "snel.replay"
REPORT_VERSION = 1

# A UTC timestamp as snelkat puts it in names (flag versions, receipts).
STAMP = re.compile(r"\d{8}T\d{6}Z")
STAMP_BYTES = re.compile(rb"\d{8}T\d{6}Z")
# Binary files at most this large are also compared with their name
# stamps masked (a flag version's table.dat holds its name).
MASKED_BYTES = 64 << 20
ISO = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(\+00:00|Z)?")
# JSON keys that hold when, where or how long, not what.
VOLATILE_KEYS = {
    "started",
    "finished",
    "created",
    "updated",
    "started_utc",
    "pid",
    "host",
    "at_ns",
    "timings",
    "cwd",
    "receipt",
    "supersedes",
    # A stage's MS fingerprint holds mtimes (issue #276).
    "ms_fingerprint",
    # How much memory, which depends on the path lengths and the allocator.
    "memory",
    "memory_estimate",
    "peak_memory_bytes",
    "peak_rss_mb",
}
SKIP_NAMES = {"table.lock"}
CASE = re.IGNORECASE if os.name == "nt" else 0
SKIP_SUFFIXES = (".log",)
SKIP_DIRS = {"receipts"}


class ReplayError(Exception):
    """A receipt that cannot be replayed as asked (exit 2)."""


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def load(path):
    try:
        receipt = legacy.modern(json.loads(Path(path).read_text(encoding="utf-8")))
    except (OSError, ValueError) as exc:
        raise ReplayError(f"{path}: not a readable receipt ({exc})") from None
    if receipt.get("schema") != "snel.receipt" or not receipt.get("command"):
        raise ReplayError(f"{path}: not a snel.receipt with a command")
    return receipt


def environment_differences(receipt, now):
    """[{key, recorded, now}] where the recorded environment differs."""
    out = []

    def check(key, old, new):
        if old != new:
            out.append({"key": key, "recorded": old, "now": new})

    old_env, new_env = receipt.get("environment") or {}, now["environment"]
    old_src, new_src = receipt.get("source") or {}, now["source"] or {}
    check("snelkat", old_env.get("snelkat"), new_env.get("snelkat"))
    check(
        "extension_sha256",
        old_src.get("extension_sha256"),
        new_src.get("extension_sha256"),
    )
    check("commit", receipt.get("commit"), now.get("commit"))
    for key in ("system", "machine"):
        check(key, old_env.get(key), new_env.get(key))
    for group in ("dependencies", "snel_environment"):
        old, new = old_env.get(group), new_env.get(group) or {}
        if old is None:
            out.append(
                {"key": group, "recorded": "not in the receipt", "now": "recorded"}
            )
            continue
        for name in sorted(old.keys() | new.keys()):
            if group == "dependencies" and name not in old:
                continue  # imported now, not then
            check(f"{group}.{name}", old.get(name), new.get(name))
    old_simd = (old_env.get("cpu") or {}).get("simd")
    new_simd = (new_env.get("cpu") or {}).get("simd")
    if old_simd is not None:
        check("cpu.simd", old_simd, new_simd)
    return out


def _modified(receipt):
    return {o["path"] for o in receipt.get("outputs") or [] if o.get("modified")}


def check_inputs(receipt, cwd, given):
    """[{path, source, status, ...}]: `same`, `unverified` (a directory with
    the recorded files and bytes and another listing), `changed`, `missing`
    or `modified by the command` (no `--input` for it)."""
    from .core_cli import _path_record

    modified = _modified(receipt)
    rows = []
    for entry in receipt.get("inputs") or []:
        recorded = entry["path"]
        if recorded in given:
            source = Path(given[recorded])
        elif recorded in modified:
            rows.append(
                {
                    "path": recorded,
                    "source": None,
                    "status": "modified by the command",
                    "detail": f"give its state before the command: "
                    f"--input {recorded}=PATH",
                }
            )
            continue
        else:
            source = _resolve(recorded, cwd)
        row = {"path": recorded, "source": source.as_posix()}
        if not source.exists():
            rows.append({**row, "status": "missing"})
            continue
        now = _path_record(source, content=False)
        if entry.get("kind") == "file":
            same = now.get("sha256") == entry.get("sha256")
            rows.append({**row, "status": "same" if same else "changed"})
        elif now.get("listing_sha256") == entry.get("listing_sha256"):
            rows.append({**row, "status": "same"})
        elif (now.get("files"), now.get("bytes")) == (
            entry.get("files"),
            entry.get("bytes"),
        ):
            rows.append(
                {
                    **row,
                    "status": "unverified",
                    "detail": "same files and bytes, another listing (mtimes)",
                }
            )
        else:
            rows.append(
                {
                    **row,
                    "status": "changed",
                    "detail": f"{now.get('files')} files, {now.get('bytes')} bytes; "
                    f"recorded {entry.get('files')}, {entry.get('bytes')}",
                }
            )
    return rows


def _relative_to(receipt, recorded_cwd):
    """The receipt with each absolute path under its recorded `cwd` made
    relative to it (in the entries and the command alike), so that `--cwd`
    moves them all."""
    base = Path(recorded_cwd)

    def rel(value):
        path = Path(value)
        if not path.is_absolute():
            return value
        try:
            return path.relative_to(base).as_posix()
        except ValueError:
            return value

    out = dict(receipt)
    out["command"] = [receipt["command"][0], *map(rel, receipt["command"][1:])]
    for key in ("inputs", "outputs"):
        out[key] = [{**e, "path": rel(e["path"])} for e in receipt.get(key) or []]
    return out


def _resolve(recorded, cwd):
    path = Path(recorded)
    return path if path.is_absolute() else Path(cwd) / path


def _place(recorded, cwd, work):
    """Where a recorded path goes under `work`: its place relative to `cwd`,
    or `_abs/<path without its anchor>` outside it."""
    path = _resolve(recorded, cwd)
    try:
        return work / path.relative_to(cwd)
    except ValueError:
        return work / "_abs" / Path(*path.parts[1:])


def plan(receipt, cwd, given, work):
    """(argv, copies, places): the command with its paths mapped, the
    (source, target) copies to make, and {recorded output: replay path}."""
    modified = _modified(receipt)
    places, copies = {}, []
    for entry in receipt.get("inputs") or []:
        recorded = entry["path"]
        source = Path(given.get(recorded) or _resolve(recorded, cwd))
        if entry.get("kind") == "file" and recorded not in modified:
            places[recorded] = source.resolve()  # read in place
            continue
        target = _place(recorded, cwd, work)
        copies.append((source, target))
        places[recorded] = target
    for entry in receipt.get("outputs") or []:
        places.setdefault(entry["path"], _place(entry["path"], cwd, work))
    argv = [places[a].as_posix() if a in places else a for a in receipt["command"][1:]]
    return argv, copies, places


def _normal_name(rel):
    return STAMP.sub("<time>", rel)


def _skipped(rel):
    parts = rel.split("/")
    return (
        parts[-1] in SKIP_NAMES
        or parts[-1].endswith(SKIP_SUFFIXES)
        or any(p in SKIP_DIRS for p in parts[:-1])
    )


def _roots(*paths):
    """Each root in its given, resolved and real forms, POSIX separators,
    longest first (so that a root inside another is replaced first)."""
    forms = set()
    for path in filter(None, paths):
        for form in (Path(path), Path(path).resolve(), Path(os.path.realpath(path))):
            forms.add(form.as_posix())
    return sorted(forms, key=len, reverse=True)


def _strip(value, roots):
    if isinstance(value, dict):
        return {
            k: _strip(v, roots)
            for k, v in value.items()
            if k not in VOLATILE_KEYS
            and "seconds" not in k
            and not k.endswith((".json", ".log"))
        }
    if isinstance(value, list):
        return [_strip(v, roots) for v in value]
    if isinstance(value, str):
        # Windows paths are written with either separator and any drive case.
        value = value.replace("\\", "/")
        for root in roots:
            value = re.sub(re.escape(root), "<root>", value, flags=CASE)
        return ISO.sub("<time>", STAMP.sub("<time>", value))
    return value


def _same_file(a, b, roots):
    if a.suffix == ".json":
        try:
            left = legacy.modern(json.loads(a.read_text(encoding="utf-8")))
            right = legacy.modern(json.loads(b.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
        else:
            return _strip(left, roots) == _strip(right, roots)
    if a.stat().st_size == b.stat().st_size and _sha256(a) == _sha256(b):
        return True
    if a.name == "FLAG_VERSION_LIST":
        return _strip(a.read_text(encoding="utf-8"), roots) == _strip(
            b.read_text(encoding="utf-8"), roots
        )
    if max(a.stat().st_size, b.stat().st_size) <= MASKED_BYTES:
        return STAMP_BYTES.sub(b"<time>", a.read_bytes()) == STAMP_BYTES.sub(
            b"<time>", b.read_bytes()
        )
    return False


def _files(root):
    """{normalised relative name: path}, skipped names left out; a name
    that two files normalise to keeps both, numbered in sorted order."""
    out = {}
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        rel = path.relative_to(root).as_posix()
        if _skipped(rel):
            continue
        name, n = _normal_name(rel), 1
        while name in out:
            n += 1
            name = f"{_normal_name(rel)}#{n}"
        out[name] = path
    return out


def compare_directories(original, replayed, roots):
    """(differing names, compared count) between two output directories."""
    left, right = _files(original), _files(replayed)
    differ = sorted(
        name
        for name in left.keys() | right.keys()
        if name not in left
        or name not in right
        or not _same_file(left[name], right[name], roots)
    )
    return differ, len(left.keys() | right.keys())


def compare_outputs(receipt, cwd, places, roots):
    from .core_cli import _path_record

    rows = []
    for entry in receipt.get("outputs") or []:
        recorded = entry["path"]
        replayed = places[recorded]
        original = _resolve(recorded, cwd)
        row = {"path": recorded, "replay": replayed.as_posix()}
        if not replayed.exists():
            rows.append({**row, "status": "differs", "detail": "not written"})
            continue
        if entry.get("kind") == "file":
            same = _sha256(replayed) == entry.get("sha256")
            rows.append({**row, "status": "same" if same else "differs"})
            continue
        if entry.get("tree_sha256"):
            now = _path_record(replayed, content=True)
            if now.get("tree_sha256") == entry["tree_sha256"]:
                rows.append({**row, "status": "same"})
                continue
        if not original.is_dir():
            rows.append(
                {
                    **row,
                    "status": "not compared",
                    "detail": "the original is gone and the receipt holds "
                    + (
                        "a tree hash that differs"
                        if entry.get("tree_sha256")
                        else "only a listing"
                    ),
                }
            )
            continue
        differ, count = compare_directories(original, replayed, roots)
        rows.append(
            {
                **row,
                "status": "differs" if differ else "same apart from times",
                "compared": count,
                **({"files": differ} if differ else {}),
            }
        )
    return rows


def _now():
    from .core_cli import _commit, _environment_record, _source

    return {
        "environment": _environment_record([]),
        "source": _source(),
        "commit": _commit(),
    }


def replay(receipt_path, into=None, given=None, cwd=None, check_only=False, log=print):
    """The replay report (a dict); see the module docstring."""
    receipt = load(receipt_path)
    given = dict(given or {})
    recorded_cwd = receipt.get("cwd")
    cwd = Path(cwd or recorded_cwd or Path.cwd()).resolve()
    if recorded_cwd:
        receipt = _relative_to(receipt, recorded_cwd)
    report = {
        "schema": REPORT_SCHEMA,
        "version": REPORT_VERSION,
        "receipt": Path(receipt_path).as_posix(),
        "command": receipt["command"],
        "cwd": cwd.as_posix(),
        "environment": environment_differences(receipt, _now()),
    }
    report["inputs"] = check_inputs(receipt, cwd, given)
    bad = [r for r in report["inputs"] if r["status"] not in ("same", "unverified")]
    if bad:
        report["verdict"] = "inputs changed"
        return report
    if check_only:
        report["verdict"] = "inputs match"
        return report
    if into is None:
        raise ReplayError("--into DIR is needed to rerun (or --check)")
    into = Path(into).resolve()
    if into.exists() and any(into.iterdir()):
        raise ReplayError(f"--into {into.as_posix()}: not empty")
    work = into / "work"
    argv, copies, places = plan(receipt, cwd, given, work)
    for source, target in copies:
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, target, symlinks=True)
        else:
            shutil.copy2(source, target)
    work.mkdir(parents=True, exist_ok=True)
    for target in places.values():
        # A run of before the rename: with its directory there the rerun
        # writes to it (`legacy.run_dir`), and the outputs compare by path.
        for path in (target, *target.parents):
            if path.name.endswith(legacy.OLD_RUN_SUFFIX):
                path.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    for name, value in (
        (receipt.get("environment") or {}).get("snel_environment") or {}
    ).items():
        if value is None:
            env.pop(name, None)
            env.pop(legacy.old_variable(name), None)  # or the child takes it over
        else:
            env[name] = value
    # The rerun imports this snelkat (a relative PYTHONPATH would not resolve
    # from the work directory).
    package = Path(__file__).resolve().parents[1].as_posix()
    env["PYTHONPATH"] = os.pathsep.join(
        [package, *filter(None, [env.get("PYTHONPATH")])]
    )
    own = into / "replay.snel-receipt.json"
    command = [
        sys.executable,
        "-c",
        "import sys; sys.argv[0] = 'snel'; from snel.core_cli import main; main()",
        "--receipt",
        own.as_posix(),
        *argv,
    ]
    report["argv"] = ["snel", "--receipt", own.as_posix(), *argv]
    log(f"snel replay: running {' '.join(report['argv'])}")
    done = subprocess.run(command, cwd=work, env=env, check=False)
    report["exit"] = {"recorded": receipt.get("exit"), "now": done.returncode}
    roots = _roots(cwd, work, recorded_cwd)
    report["outputs"] = compare_outputs(receipt, cwd, places, roots)
    statuses = {r["status"] for r in report["outputs"]}
    if done.returncode != (receipt.get("exit") or 0) or "differs" in statuses:
        report["verdict"] = "differs"
    elif "not compared" in statuses:
        report["verdict"] = "not compared"
    else:
        report["verdict"] = "reproduced"
    (into / "replay.json").write_text(
        json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n"
    )
    return report


EXIT = {
    "reproduced": 0,
    "inputs match": 0,
    "differs": 1,
    "not compared": 1,
    "inputs changed": 3,
}


def _given(pairs):
    out = {}
    for pair in pairs or []:
        recorded, sep, path = pair.partition("=")
        if not sep or not recorded or not path:
            raise ReplayError(f"--input {pair}: give RECORDED=PATH")
        out[recorded] = path
    return out


def _print(report):
    print(f"snel replay: {report['verdict']}")
    for d in report["environment"]:
        print(f"  environment {d['key']}: recorded {d['recorded']}, now {d['now']}")
    for r in report["inputs"]:
        extra = f" ({r['detail']})" if r.get("detail") else ""
        print(f"  input {r['path']}: {r['status']}{extra}")
    for r in report.get("outputs") or []:
        extra = f" ({r['detail']})" if r.get("detail") else ""
        print(f"  output {r['path']}: {r['status']}{extra}")
        for name in (r.get("files") or [])[:20]:
            print(f"    {name}")
    if "exit" in report and report["exit"]["now"] != (report["exit"]["recorded"] or 0):
        print(
            f"  exit: recorded {report['exit']['recorded']}, now {report['exit']['now']}"
        )


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="snel replay",
        description="Rerun the command a receipt records on copies of its "
        "inputs and compare the outputs (issue #391): reproduced (exit 0), "
        "differs or not compared (1), inputs changed (3).",
    )
    parser.add_argument("receipt", help="a snel.receipt JSON file")
    parser.add_argument(
        "--into",
        help="an empty or new directory for the copies, the rerun's outputs, "
        "its receipt and replay.json",
    )
    parser.add_argument(
        "--input",
        action="append",
        metavar="RECORDED=PATH",
        help="read the input recorded as RECORDED from PATH (repeatable); "
        "needed for an input the command modified, such as a pipeline "
        "command's MS, which must be given in its state before the command",
    )
    parser.add_argument(
        "--cwd",
        help="the directory the receipt's relative paths resolve against "
        "(default: the receipt's cwd, recorded from version 6; else the "
        "current directory)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="compare the environment and the inputs only; do not rerun",
    )
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    args = parser.parse_args(argv)
    try:
        report = replay(
            args.receipt,
            into=args.into,
            given=_given(args.input),
            cwd=args.cwd,
            check_only=args.check,
            log=lambda text: print(text, file=sys.stderr, flush=True),
        )
    except ReplayError as exc:
        print(f"snel replay: refused\n{exc}", file=sys.stderr)
        raise SystemExit(2) from None
    if args.json:
        print(json.dumps(report, indent=1))
    else:
        _print(report)
    code = EXIT[report["verdict"]]
    if code:
        raise SystemExit(code)
    return report
