# SPDX-License-Identifier: MIT
"""Per-stage profiles of a run: `RANG_PROFILE` (issue #443).

Unset (the default), nothing here runs and a run's files are what they were.
`RANG_PROFILE=1` makes `core_pipeline.execute` write `profile/<stage>.json` in
the run directory for each stage it runs, and name the file in the stage's
entry of `state.json` (`"profile"`):

- `wall_seconds`;
- `cpu`: user and system seconds of this process (`self`) and of the child
  processes it waited for during the stage (`children`: gemclean, the
  calibrate chain's concurrent section, `data.processes` workers);
- `threads`: CPU seconds per thread of this process from `/proc/self/task`
  (Linux), the main thread apart from the others, which are the Rust core's
  rayon workers and Python's own threads. A thread that ended during the stage
  is missing from the split (its time is still in `cpu.self`); the split's
  `missing_seconds` says how much;
- `memory`: peak resident set of this process and of the largest child so far
  (`getrusage`, so both are the run's peaks up to the end of the stage, not the
  stage's alone), the resident set at the start and end, and page faults;
- `io`: bytes read and written by this process (`/proc/self/io`: `rchar` and
  `wchar` count every read and write call, `read_bytes` and `write_bytes` what
  reached the storage layer).

The stage's own phase timers (calibrate per term, flag per group, gemclean's
`seconds`) stay where the stage writes them: its summary in `state.json` and
its own reports. No `core_profile.profile()` is opened around the stage,
because an open profile makes some readers run serially (`applycal`'s overlap,
`core_tasks`' read-ahead) and would change what is measured.

`RANG_PROFILE=spy` also samples the process with py-spy (`--native
--threads`) when `py-spy` is on the PATH, into
`profile/<stage>.speedscope.json`; without py-spy the stage runs as with `1`
and the JSON says so. py-spy sees the Python threads and the native frames
under them, not the rayon workers (their time is in `threads`). It needs
permission to read this process (`ptrace_scope` 0, or root).

On Windows (no `resource` module, no `/proc`): CPU of the process from
`os.times`, its peak working set, no thread split, faults, children's peak or
I/O bytes (those fields are null), and children's CPU only as far as
`os.times` reports it. The module imports nothing POSIX-only at load, so
every command runs on Windows with `RANG_PROFILE` unset.

Profiling changes no result: the files are written after the stage returns.
"""

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from . import rusage

VARIABLE = "RANG_PROFILE"
MODES = ("1", "spy")


def mode(environ=None):
    """`None` (off), `"1"` or `"spy"`; any other value is an error."""
    value = (os.environ if environ is None else environ).get(VARIABLE, "")
    if value in ("", "0"):
        return None
    if value not in MODES:
        raise ValueError(f"{VARIABLE}={value!r}: unset, 0, 1 or spy")
    return value


def _ticks():
    try:
        return os.sysconf("SC_CLK_TCK")
    except (ValueError, OSError, AttributeError):
        return 100


def _threads():
    """`{tid: (name, cpu seconds)}` of this process's threads, {} off Linux."""
    task = Path("/proc/self/task")
    if not task.is_dir():
        return {}
    tick = _ticks()
    out = {}
    for entry in task.iterdir():
        try:
            stat = (entry / "stat").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue  # the thread ended while we looked
        # The name is in parentheses and may hold spaces; fields follow ")".
        name = stat[stat.index("(") + 1 : stat.rindex(")")]
        fields = stat[stat.rindex(")") + 2 :].split()
        # utime and stime are fields 14 and 15 of stat(5); 12 and 13 here.
        out[int(entry.name)] = (name, (int(fields[11]) + int(fields[12])) / tick)
    return out


def _io():
    """`/proc/self/io` as integers, {} where it cannot be read."""
    try:
        text = Path("/proc/self/io").read_text(encoding="ascii")
    except OSError:
        return {}
    out = {}
    for line in text.splitlines():
        key, _, value = line.partition(":")
        if value.strip().isdigit():
            out[key.strip()] = int(value)
    return out


def _rss_bytes():
    """The resident set now, from `/proc/self/statm`; None off Linux."""
    try:
        pages = int(Path("/proc/self/statm").read_text(encoding="ascii").split()[1])
    except (OSError, IndexError, ValueError):
        return None
    return pages * os.sysconf("SC_PAGE_SIZE")


class _Usage:
    """The `getrusage` fields a profile reads; on Windows, where there is
    no `resource` module (X1), CPU from `os.times` and the peak working set
    from `rusage.peak_rss_bytes`, children's CPU from `os.times` (zero there
    unless a child was waited for by `os.wait`), faults and the children's
    peak unknown (None)."""

    def __init__(self, utime, stime, maxrss_bytes, minflt, majflt):
        self.ru_utime = utime
        self.ru_stime = stime
        self.maxrss_bytes = maxrss_bytes
        self.ru_minflt = minflt
        self.ru_majflt = majflt


def _usage(children=False):
    if sys.platform == "win32":
        times = os.times()
        if children:
            return _Usage(times.children_user, times.children_system, None, None, None)
        return _Usage(times.user, times.system, rusage.peak_rss_bytes(), None, None)
    import resource  # POSIX only (X1, python/rang/rusage.py)

    u = resource.getrusage(
        resource.RUSAGE_CHILDREN if children else resource.RUSAGE_SELF
    )
    return _Usage(
        u.ru_utime, u.ru_stime, _maxrss_bytes(u.ru_maxrss), u.ru_minflt, u.ru_majflt
    )


def _minus(a, b):
    return None if a is None or b is None else a - b


def _maxrss_bytes(kb):
    # ru_maxrss is in kilobytes on Linux, bytes on macOS.
    return int(kb) if sys.platform == "darwin" else int(kb) * 1024


class StageProfile:
    """The profile of one stage; a context manager around the stage's work.
    `path` is where the JSON goes, `record` what it held once written."""

    def __init__(self, run_dir, stage, how):
        self.stage = stage
        self.mode = how
        self.dir = Path(run_dir) / "profile"
        self.path = self.dir / f"{stage}.json"
        self.record = None
        self._spy = None
        self._spy_note = None

    def __enter__(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        self._t0 = time.perf_counter()
        self._self0 = _usage()
        self._child0 = _usage(children=True)
        self._threads0 = _threads()
        self._io0 = _io()
        self._rss0 = _rss_bytes()
        if self.mode == "spy":
            self._start_spy()
        return self

    def _start_spy(self):
        exe = shutil.which("py-spy")
        if exe is None:
            self._spy_note = "py-spy is not on the PATH; profiled as RANG_PROFILE=1"
            return
        out = self.dir / f"{self.stage}.speedscope.json"
        try:
            self._spy = subprocess.Popen(
                [
                    exe,
                    "record",
                    "--native",
                    "--threads",
                    "--pid",
                    str(os.getpid()),
                    "--format",
                    "speedscope",
                    "--output",
                    str(out),
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
        except OSError as exc:
            self._spy_note = f"py-spy did not start: {exc}"
            self._spy = None

    def _stop_spy(self):
        if self._spy is None:
            return
        try:
            if sys.platform == "win32":
                self._spy.terminate()  # no SIGINT to a child on Windows
            else:
                self._spy.send_signal(signal.SIGINT)
            _, err = self._spy.communicate(timeout=120)
        except subprocess.TimeoutExpired:
            self._spy.kill()
            _, err = self._spy.communicate()
        if self._spy.returncode not in (
            0,
            1 if sys.platform == "win32" else 0,
            -signal.SIGINT,
        ):
            text = (err or b"").decode(errors="replace").strip().splitlines()
            self._spy_note = f"py-spy exited {self._spy.returncode}: " + (
                text[-1] if text else "no message"
            )

    def __exit__(self, exc_type, exc, tb):
        wall = time.perf_counter() - self._t0
        self._stop_spy()
        self_1 = _usage()
        child1 = _usage(children=True)
        threads1 = _threads()
        io1 = _io()

        def cpu(a, b):
            return {
                "user_seconds": round(b.ru_utime - a.ru_utime, 3),
                "system_seconds": round(b.ru_stime - a.ru_stime, 3),
            }

        main = os.getpid()
        per = []
        for tid, (name, seconds) in sorted(threads1.items()):
            before = self._threads0.get(tid, (name, 0.0))[1]
            per.append(
                {"tid": tid, "name": name, "seconds": round(seconds - before, 3)}
            )
        spent_self = (self_1.ru_utime - self._self0.ru_utime) + (
            self_1.ru_stime - self._self0.ru_stime
        )
        seen = sum(p["seconds"] for p in per)
        main_seconds = sum(p["seconds"] for p in per if p["tid"] == main)
        record = {
            "stage": self.stage,
            "mode": self.mode,
            "outcome": "failed" if exc_type else "done",
            "wall_seconds": round(wall, 3),
            "cpu": {
                "self": cpu(self._self0, self_1),
                "children": cpu(self._child0, child1),
            },
            "threads": {
                "main_seconds": round(main_seconds, 3),
                "other_seconds": round(seen - main_seconds, 3),
                "missing_seconds": round(max(0.0, spent_self - seen), 3)
                if per
                else None,
                "count_start": len(self._threads0) or None,
                "count_end": len(threads1) or None,
                "busiest": sorted(
                    (p for p in per if p["seconds"] > 0),
                    key=lambda p: -p["seconds"],
                )[:16],
            },
            "memory": {
                "peak_rss_bytes": self_1.maxrss_bytes,
                "children_peak_rss_bytes": child1.maxrss_bytes,
                "rss_start_bytes": self._rss0,
                "rss_end_bytes": _rss_bytes(),
                "minor_faults": _minus(self_1.ru_minflt, self._self0.ru_minflt),
                "major_faults": _minus(self_1.ru_majflt, self._self0.ru_majflt),
                "children_major_faults": _minus(
                    child1.ru_majflt, self._child0.ru_majflt
                ),
            },
            "io": {k: io1[k] - self._io0.get(k, 0) for k in sorted(io1)} or None,
        }
        if self.mode == "spy":
            out = self.dir / f"{self.stage}.speedscope.json"
            record["spy"] = {
                "speedscope": out.name if out.exists() else None,
                "note": self._spy_note,
            }
        tmp = self.path.with_suffix(".json.tmp")
        with tmp.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(record, indent=1, sort_keys=True) + "\n")
        os.replace(tmp, self.path)
        self.record = record
        return False


__all__ = ["MODES", "VARIABLE", "StageProfile", "mode"]
