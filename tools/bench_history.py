# SPDX-License-Identifier: MIT
"""Record dev_bench.py receipts and report stage wall times and output changes."""

import argparse
import json
import sys
from bisect import insort
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from itertools import pairwise
from pathlib import Path
from statistics import median

HISTORY = (
    Path(__file__).resolve().parents[1] / "research/results/dev-fixtures/history.jsonl"
)
HASHES = ("sha256", "ms_sha256", "flagversions_sha256")


def normalize(bench, host=None):
    # dev_bench checkpoints after each stage, before the run has finished.
    if "total_seconds" not in bench or not bench["stages"]:
        raise ValueError("incomplete bench.json")
    started = datetime.strptime(bench["date"], "%Y-%m-%dT%H:%M:%S%z")
    run = {
        "commit": bench.get("snel_commit") or bench.get("rang_commit"),
        "fixture": bench["fixture"],
        "host": host or bench["host"],
        "started": started.astimezone(timezone.utc).isoformat(),
        "host_load": bench.get("host_load"),
        "threads": bench.get("threads"),
        "total_seconds": bench["total_seconds"],
        "stages": {},
    }
    for key in ("commit", "fixture", "host"):
        if not run[key]:
            raise ValueError(f"missing {key} in bench.json")
    for name, stage in bench["stages"].items():
        run["stages"][name] = {
            "rc": stage["rc"],
            "seconds": stage["seconds"],
            "cpu_seconds": stage.get("cpu_seconds"),
            "max_rss_gb": stage.get("max_rss_gb"),
            **{key: stage.get(key, {}) for key in HASHES},
        }
    return run


def identity(run):
    return run["commit"], run["fixture"], run["host"], run["started"]


def record(path, run):
    """Append once, including when the same receipt is imported out of order."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+", encoding="utf-8", newline="\n") as history:
        if sys.platform != "win32":
            import fcntl

            fcntl.flock(history, fcntl.LOCK_EX)
        history.seek(0)
        key = identity(run)
        separator = ""
        for line in history:
            if identity(json.loads(line)) == key:
                return False
            separator = "" if line.endswith("\n") else "\n"
        text = json.dumps(run, separators=(",", ":"), allow_nan=False)
        history.write(separator + text + "\n")
    return True


def recent(path, last):
    """Keep only the last N receipts per series, even for large per-file maps."""
    groups = defaultdict(list)
    if path.exists():
        with path.open(encoding="utf-8") as history:
            for line in history:
                run = json.loads(line)
                runs = groups[run["fixture"], run["host"]]
                insort(runs, run, key=lambda r: r["started"])
                if len(runs) > last:
                    runs.pop(0)
    return groups


def wall_median(stages):
    if len(stages) != 3 or any(s is None or s["rc"] for s in stages):
        return None
    # Compare at the recorded decimal precision, including exactly +/-15%.
    return median(Decimal(str(s["seconds"])) for s in stages)


def wall_change(current, previous):
    if current is None or previous is None:
        return "-", False
    if previous == 0:
        return ("from zero", True) if current else ("0.0%", False)
    delta = 100 * (current - previous) / previous
    return f"{delta:+.1f}%", abs(delta) > 15


def hash_changes(runs, name):
    """Count added, removed and changed paths, including a change later reverted."""
    for before, after in pairwise(runs):
        for key in HASHES:
            old = before["stages"].get(name, {}).get(key, {})
            new = after["stages"].get(name, {}).get(key, {})
            if old == new:
                continue
            paths = sorted(
                p for p in old.keys() | new.keys() if old.get(p) != new.get(p)
            )
            first = paths[0]
            yield (
                f"{after['started']} (`{before['commit']}` -> `{after['commit']}`), "
                f"{name} {key}, {len(paths)} changed, first `{first}` "
                f"(`{old.get(first, 'absent')[:12]}` -> `{new.get(first, 'absent')[:12]}`)"
            )


def display(value):
    return "-" if value is None else str(value)


def report(path, last):
    groups = recent(path, last)
    print("# Dev fixture history\n")
    print(
        f"Last {last} runs per fixture and host. Wall medians use three successful stages."
    )
    print(
        "Flags mark wall changes over 15% in either direction, hash changes and failed stages."
    )
    if not groups:
        print("\nNo runs recorded.")
    flagged = False
    for (fixture, host), runs in sorted(groups.items()):
        latest = runs[-1]
        print(f"\n## {fixture} on {host}\n")
        print(f"Latest `{latest['commit']}` at {latest['started']} ({len(runs)} runs).")
        load = latest["host_load"]
        if load:
            print(f"Load averages (1/5/15 min) {', '.join(map(str, load))}.")
        print()
        print(
            "| Stage | Latest wall (s) | CPU (s) | Peak RSS (GiB) | Median (s) | Previous (s) | Change | Flags |"
        )
        print("| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |")
        details = []
        for name in sorted({s for run in runs for s in run["stages"]}):
            stages = [run["stages"].get(name) for run in runs]
            stage = stages[-1] or {}
            current = wall_median(stages[-3:])
            previous = wall_median(stages[-6:-3])
            change, moved = wall_change(current, previous)
            flags = []
            if moved:
                flags.append("wall")
            changes = list(hash_changes(runs, name))
            if changes:
                flags.append("hash")
                details.extend(changes)
            if stage.get("rc"):
                flags.append(f"exit {stage['rc']}")
            if flags:
                flagged = True
            cells = [
                name,
                stage.get("seconds"),
                stage.get("cpu_seconds"),
                stage.get("max_rss_gb"),
                current,
                previous,
                change,
                f"**{', '.join(flags)}**" if flags else "-",
            ]
            print("| " + " | ".join(map(display, cells)) + " |")
        if details:
            print("\n### SHA-256 changes\n")
            for detail in details:
                print(f"- {detail}")
    return int(flagged)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--history", type=Path, default=HISTORY, help="JSONL history path"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("record", help="append a completed bench.json once")
    add.add_argument("bench", type=Path)
    add.add_argument("--host", help="override the host in the receipt")
    show = commands.add_parser("report", help="print Markdown and exit 1 on flags")
    show.add_argument(
        "--last", type=int, default=6, help="runs per fixture and host (default 6)"
    )
    args = parser.parse_args(argv)
    try:
        if args.command == "record":
            run = normalize(
                json.loads(args.bench.read_text(encoding="utf-8")), args.host
            )
            added = record(args.history, run)
            print("Recorded" if added else "Already recorded", *identity(run))
            return 0
        if args.last < 1:
            parser.error("--last must be positive")
        return report(args.history, args.last)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
