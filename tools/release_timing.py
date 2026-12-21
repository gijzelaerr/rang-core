# SPDX-License-Identifier: MIT
"""Full-size timings of a release against the one before it (issue #407).

The release checklist runs this once per release, in one exclusive night hold
on nash, so that the release notes give measured full-size times (every
figure since 0.4.0 came from cuts). Two builds, `--release VERSION=SNEL`
and `--previous VERSION=SNEL` (each a `snel` executable, usually a
venv's; `install` makes one), run on the same input one after the other:

- `--ms MS --config CONFIG`: the full run (UHF gate run D when its MS is
  staged). The MS is copied into `<out>/<version>/` for each build (flag,
  calibrate, apply and selfcal write in place), each stage of `--stages` runs
  with `snel <stage> CONFIG COPY --run-dir RUN` and `SNEL_PROFILE=1`, and
  the copy is deleted before the next build (`--keep` keeps it), so the disk
  needs room for one copy, which is checked first.
- `--fixture NAME` (repeatable; e.g. dev-img-3k and dev-cal, the D imaging
  and calibrator cuts) when D is not staged: `tools/dev_bench.py NAME` per
  build, the same configuration for both.

Per stage the record holds the wall seconds, exit code, CPU seconds of the
stage's processes and peak RSS (`tools/dev_bench.py`'s measure, `/usr/bin/time
-v` on Linux), and from the run directory: the stage's `seconds` in
`state.json`, its `SNEL_PROFILE` file (`profile/<stage>.json`, from 0.7.0),
calibrate's per-term timers (`calibrate/summary.json` steps, issue #312) and
GeMClean's phase seconds (`*-report.json` under `image/` and `selfcal/`).
Outputs are not compared: a release changes results, which its notes list.

    python tools/release_timing.py install 0.6.0 --venv ~/Build/tmp/rt/venv-0.6.0
    python3 tools/release_timing.py run --set uhf-d --dry-run \\
      --release 0.7.0=<venv>/bin/snel --previous 0.6.0=<venv>/bin/snel \\
      --threads 36 --host-label nash --out ~/rang-data/outputs/<date>-release-timing-0.7.0
    (the same without --dry-run)
    python tools/release_timing.py table research/results/release-timing/0.7.0.json
    python tools/release_timing.py receipt research/results/release-timing/0.7.0.json

`--set uhf-d` is UHF gate run D's MS on nash with `uhf-dev.yaml`, `--set cuts`
the dev-img-3k and dev-cal fixtures; `--ms`/`--config` or `--fixture` name
any other input.

Speed comparisons run on a fast Linux host only (owner, 2026-12-19: nash), so
`run` refuses any other system, WSL included; `--dry-run` lists the plan
anywhere. The run takes the main checkout's heavy lock itself (`--lock`,
default `~/Github/rang/tools/heavy_lock.py`): started outside a hold, it runs
itself again under `heavy_lock.py run --` (exclusive, which waits for an idle
host); started inside one, it checks that the hold is exclusive (the host's
whole capacity) and refuses a shared one unless `--shared-host`, which labels
every receipt "shared host". It pins itself, and so every stage, to `--cpus`
(a list such as `0-17,20`, or `node0`; nash numbers its two sockets
interleaved, node0 the even CPUs) or to the first `--threads` CPUs it may run
on, sets the thread variables to that count, and records both. The disk check
counts the user quota as well as the file system (`quota -w`; nash's quota
is the limit that ends runs, research/STATE.md), keeping `--quota-keep-gb`
below the hard limit.

`run` writes `<out>/timing.json` as it goes and, at the end,
`research/results/release-timing/<release>.json` (`--results`) and
`<out>/tool-timings-rows.md`; `table` prints the CHANGELOG table from it and
`receipt` the `research/tool-timings.md` rows. Nothing here changes a code
path: the harness only reads what the stages write.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "research" / "results" / "release-timing"
STAGES = ("flag", "calibrate", "apply", "image", "selfcal")
GIB = 1024**3
# Free space kept beyond one MS copy (run directories, flag versions, logs).
MARGIN = 0.1
# The release's full-size timing sets (`--set`): UHF gate run D on nash
# (research/uhf-gate.md; tools/dev_fixtures.py's D_MS), or its imaging and
# calibrator cuts when D is not staged.
SETS = {
    "uhf-d": {
        "ms": "~/rang-data/outputs/uhf-gate-20261126/D/1752418159.ms",
        "config": str(ROOT / "research" / "results" / "uhf-gate" / "uhf-dev.yaml"),
    },
    "cuts": {"fixtures": ["dev-img-3k", "dev-cal"]},
}
# The main checkout's lock (AGENTS.md: share a host through its copy).
LOCK = Path.home() / "Github" / "rang" / "tools" / "heavy_lock.py"


def build(spec):
    """`VERSION=SNEL` as (version, path)."""
    version, sep, path = spec.partition("=")
    if not sep or not version or not path:
        raise argparse.ArgumentTypeError(f"{spec!r}: give VERSION=PATH-TO-SNEL")
    return version, path


def tree_bytes(path):
    """Bytes of the files under `path` (sizes, not blocks)."""
    total = 0
    for root, _, files in os.walk(path):
        for name in files:
            p = os.path.join(root, name)
            if not os.path.islink(p):
                total += os.path.getsize(p)
    return total


def quota_free(text, keep_gb):
    """Bytes left under the user quota's hard limit less `keep_gb`, from
    `quota -w` output (sizes in 1 KiB blocks), or None when it names no
    limit. The tightest file system counts."""
    best = None
    for line in text.splitlines():
        fields = line.split()
        # "<fs> <blocks>[*] <quota> <limit> ..."; -w keeps a row on one line.
        if len(fields) < 4 or not fields[1].rstrip("*").isdigit():
            continue
        used, limit = int(fields[1].rstrip("*")), int(fields[3])
        if limit <= 0:
            continue
        free = (limit - used) * 1024 - keep_gb * GIB
        best = free if best is None else min(best, free)
    return best


def _quota_text():
    if not shutil.which("quota"):
        return ""
    got = subprocess.run(["quota", "-w"], capture_output=True, text=True, check=False)
    return got.stdout


def room_for(src, dest_dir, keep_gb=0.0, quota_text=None):
    """None when `dest_dir`'s file system, and the user quota less
    `keep_gb`, hold a copy of `src` plus MARGIN, else the message."""
    need = tree_bytes(src) * (1 + MARGIN)
    dest_dir.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(dest_dir).free
    if free < need:
        return (
            f"{dest_dir} has {free / GIB:.1f} GiB free; a copy of {src} needs "
            f"{need / GIB:.1f} GiB with {MARGIN:.0%} margin"
        )
    quota = quota_free(_quota_text() if quota_text is None else quota_text, keep_gb)
    if quota is not None and quota < need:
        return (
            f"the user quota leaves {quota / GIB:.1f} GiB (keeping {keep_gb:g} GB "
            f"below the hard limit); a copy of {src} needs {need / GIB:.1f} GiB"
        )
    return None


def parse_cpus(spec, nodes=None):
    """CPU numbers of `spec`: `0-17,20`, or `nodeN` (that NUMA node's
    cpulist, read from /sys unless `nodes` maps names to lists)."""
    out = []
    for part in spec.split(","):
        part = part.strip()
        if part.startswith("node"):
            if nodes is None:
                path = Path(f"/sys/devices/system/node/{part}/cpulist")
                try:
                    cpus = parse_cpus(path.read_text().strip())
                except OSError:
                    raise SystemExit(f"release_timing: no NUMA node {part!r}") from None
            else:
                cpus = nodes[part]
            out += cpus
        elif "-" in part:
            a, b = part.split("-")
            out += range(int(a), int(b) + 1)
        elif part:
            out.append(int(part))
    if not out or len(set(out)) != len(out):
        raise SystemExit(f"release_timing: --cpus {spec!r} names no CPU or one twice")
    return out


def pinning(cpus_spec, threads, allowed):
    """(cpus, threads): `--cpus` and `--threads` made to agree. With only
    `--threads`, the first that many of the CPUs this process may run on;
    with neither, all of them and the threads left to the stages."""
    allowed = sorted(allowed)
    if cpus_spec:
        cpus = parse_cpus(cpus_spec)
        missing = sorted(set(cpus) - set(allowed))
        if missing:
            raise SystemExit(
                f"release_timing: --cpus names CPUs {missing} this host lacks"
            )
        if threads and threads != len(cpus):
            raise SystemExit(
                f"release_timing: --threads {threads} but --cpus names {len(cpus)} CPUs"
            )
        return cpus, len(cpus)
    if threads:
        if threads > len(allowed):
            raise SystemExit(
                f"release_timing: --threads {threads} but {len(allowed)} CPUs are allowed"
            )
        return allowed[:threads], threads
    return allowed, None


def _allowed_cpus():
    if hasattr(os, "sched_getaffinity"):
        return sorted(os.sched_getaffinity(0))
    return list(range(os.cpu_count() or 1))


def comparison_host_problem(system=None, osrelease=None):
    """Why this host cannot give comparison timings, or None. Speed
    comparisons run on a fast Linux host (owner, 2026-12-19), not on
    Windows or WSL."""
    system = sys.platform if system is None else system
    if not system.startswith("linux"):
        return f"{system} is not Linux; time on nash"
    if osrelease is None:
        try:
            osrelease = Path("/proc/sys/kernel/osrelease").read_text()
        except OSError:
            osrelease = ""
    if "microsoft" in osrelease.lower():
        return "this is WSL; time on nash"
    return None


def load_lock(path):
    """The heavy_lock module at `path` (the main checkout's copy)."""
    spec = importlib.util.spec_from_file_location("heavy_lock", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def hold_kind(held, capacity):
    """'exclusive', 'shared' or None for a hold of `held` (slots, GB) on a
    host of `capacity` slots: an exclusive hold gets the whole capacity."""
    if held is None:
        return None
    return "exclusive" if held[0] >= capacity else "shared"


def _json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def stage_details(run_dir, stage):
    """What the run directory says about `stage`: `state.json`'s status and
    seconds, the SNEL_PROFILE CPU and memory, calibrate's per-term seconds and
    GeMClean's phase seconds. Missing pieces are left out (an older release
    writes no profile)."""
    run_dir = Path(run_dir)
    out = {}
    state = _json(run_dir / "state.json") or {}
    entry = (state.get("stages") or {}).get(stage) or {}
    for key in ("status", "seconds", "version", "code"):
        if key in entry:
            out[f"state_{key}"] = entry[key]
    profile = _json(run_dir / "profile" / f"{stage}.json")
    if profile:
        cpu = profile.get("cpu") or {}
        mem = profile.get("memory") or {}
        out["profile"] = {"cpu": cpu, "memory": mem, "io": profile.get("io")}
    if stage == "calibrate":
        summary = _json(run_dir / "calibrate" / "summary.json") or {}
        terms = [
            {"type": s.get("type"), "name": s.get("name"), "seconds": s["seconds"]}
            for s in summary.get("steps") or ()
            if isinstance(s, dict) and isinstance(s.get("seconds"), dict)
        ]
        if terms:
            out["terms"] = terms
    if stage in ("image", "selfcal"):
        reports = {}
        where = run_dir / stage
        for p in sorted(where.rglob("*-report.json")) if where.is_dir() else ():
            secs = (_json(p) or {}).get("seconds")
            if isinstance(secs, dict):
                reports[p.relative_to(run_dir).as_posix()] = secs
        if reports:
            out["gemclean_seconds"] = reports
    return out


def snel_version(snel_cli):
    """`snel.__version__` and the build's commit as the build reports them."""
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import dev_bench
    finally:
        sys.path.pop(0)
    python = dev_bench._python_of(snel_cli)
    got = subprocess.run(
        [python, "-c", dev_bench.VERSION_CODE],
        capture_output=True,
        text=True,
        check=False,
    )
    return {
        "python": python,
        "version": got.stdout.strip() or None,
        "commit": dev_bench._commit(snel_cli),
    }


def run_ms(version, snel_cli, args, out):
    """One build on a copy of the MS: each stage timed, the copy removed."""
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import dev_bench
    finally:
        sys.path.pop(0)
    src = Path(args.ms).expanduser()
    where = out / version
    problem = room_for(src, where, args.quota_keep_gb)
    if problem:
        raise SystemExit(f"release_timing: {problem}")
    ms = where / src.name
    if ms.exists():
        raise SystemExit(f"release_timing: {ms} exists; give a fresh --out")
    t0 = time.time()
    shutil.copytree(src, ms, symlinks=True)
    flags = src.with_name(src.name + ".flagversions")
    if flags.is_dir():
        shutil.copytree(flags, ms.with_name(ms.name + ".flagversions"), symlinks=True)
    rec = {"copy_seconds": round(time.time() - t0, 1), "stages": {}}
    env = dict(os.environ, SNEL_PROFILE="1")
    if args.threads:
        env["RAYON_NUM_THREADS"] = env["OMP_NUM_THREADS"] = str(args.threads)
    run_dir = where / "run"
    for stage in args.stages:
        got = dev_bench.run_stage(
            snel_cli,
            stage,
            Path(args.config).expanduser(),
            ms,
            run_dir,
            where / f"{stage}.log",
            env,
        )
        got.update(stage_details(run_dir, stage))
        rec["stages"][stage] = got
        print(
            f"{version} {stage}: rc {got['rc']}, {got['seconds']} s, CPU "
            f"{got.get('cpu_seconds')} s, peak RSS {got.get('max_rss_gb')} GB",
            flush=True,
        )
        if got["rc"]:
            break
    if not args.keep:
        for path in (ms, ms.with_name(ms.name + ".flagversions")):
            if path.exists():
                dev_bench.writable(path)
                shutil.rmtree(path)
    return rec


def run_fixture(version, snel_cli, fixture, args, out):
    """One build on a dev fixture through tools/dev_bench.py."""
    where = out / version / fixture
    cmd = [
        sys.executable,
        str(ROOT / "tools" / "dev_bench.py"),
        fixture,
        "--out",
        str(where),
        "--snel-cli",
        snel_cli,
    ]
    if args.threads:
        cmd += ["--threads", str(args.threads)]
    if args.fixtures:
        cmd += ["--fixtures", args.fixtures]
    env = dict(os.environ, SNEL_PROFILE="1")
    rc = subprocess.run(cmd, env=env, check=False).returncode
    bench = _json(where / "bench.json") or {"stages": {}}
    stages = {}
    for stage, got in (bench.get("stages") or {}).items():
        keep = {k: got.get(k) for k in ("rc", "seconds", "cpu_seconds", "max_rss_gb")}
        keep["io_wait_seconds"] = dev_bench_wait(got)
        keep.update(stage_details(where / "run", stage))
        stages[stage] = keep
    return {"rc": rc, "bench": str(where / "bench.json"), "stages": stages}


def dev_bench_wait(rec):
    io = rec.get("io") or {}
    return io.get("cgroup_io_some_seconds", io.get("d_state_seconds"))


def check_args(args):
    """Resolve `--set` and refuse inconsistent arguments (before anything
    is read or written)."""
    (release, _), (previous, _) = args.release, args.previous
    if release == previous:
        raise SystemExit("release_timing: --release and --previous name one version")
    if args.set:
        if args.ms or args.fixture:
            raise SystemExit("release_timing: give --set, or --ms/--fixture, not both")
        chosen = SETS[args.set]
        args.ms, args.config = chosen.get("ms"), args.config or chosen.get("config")
        args.fixture = list(chosen.get("fixtures") or ()) or None
    if bool(args.ms) == bool(args.fixture):
        raise SystemExit("release_timing: give --ms with --config, or --fixture")
    if args.ms and not args.config:
        raise SystemExit("release_timing: --ms needs --config")
    if args.shared_host and args.mem is None:
        raise SystemExit("release_timing: --shared-host needs --mem (GB for the hold)")


def plan(args, cpus, threads):
    """What `run` would do, in order, without doing it: no directory is
    made and no build is started."""
    out = Path(args.out).expanduser()
    (release, new), (previous, old) = args.release, args.previous
    steps = []
    for k, (version, snel_cli) in enumerate(
        [(previous, old), (release, new)] * args.pairs
    ):
        label = version if args.pairs == 1 else f"{version}-{k // 2 + 1}"
        where = out / label
        if args.ms:
            src = Path(args.ms).expanduser()
            ms = where / src.name
            steps.append(
                {
                    "label": label,
                    "version": version,
                    "do": "copy",
                    "from": str(src),
                    "to": str(ms),
                }
            )
            for stage in args.stages:
                cmd = [snel_cli, stage, str(Path(args.config).expanduser()), str(ms)]
                steps.append(
                    {
                        "label": label,
                        "version": version,
                        "do": stage,
                        "command": [*cmd, "--run-dir", str(where / "run")],
                    }
                )
            if not args.keep:
                steps.append(
                    {
                        "label": label,
                        "version": version,
                        "do": "remove",
                        "path": str(ms),
                    }
                )
        else:
            for fx in args.fixture:
                cmd = [
                    "tools/dev_bench.py",
                    fx,
                    "--out",
                    str(where / fx),
                    "--snel-cli",
                    snel_cli,
                ]
                if threads:
                    cmd += ["--threads", str(threads)]
                if args.fixtures:
                    cmd += ["--fixtures", args.fixtures]
                steps.append(
                    {"label": label, "version": version, "do": fx, "command": cmd}
                )
    src = Path(args.ms).expanduser() if args.ms else None
    return {
        "host_label": args.host_label or platform.node(),
        "host_problem": comparison_host_problem(),
        "hold": "shared (--shared-host)" if args.shared_host else "exclusive",
        "lock": str(args.lock),
        "cpus": cpus,
        "threads": threads,
        "copy_bytes": tree_bytes(src) if src is not None and src.is_dir() else None,
        "out": str(out),
        "steps": steps,
    }


def plan_text(p):
    lines = [
        f"host {p['host_label']}"
        + (f" (refused: {p['host_problem']})" if p["host_problem"] else ""),
        f"hold {p['hold']} through {p['lock']}",
        (
            f"pinned to {len(p['cpus'])} CPUs {compact_cpus(p['cpus'])}, "
            f"{p['threads'] or 'default'} threads"
        ),
    ]
    if p["copy_bytes"] is not None:
        lines.append(f"one MS copy at a time: {p['copy_bytes'] / GIB:,.1f} GiB")
    for st in p["steps"]:
        what = st.get("command") or [
            st.get("from", st.get("path", "")),
            st.get("to", ""),
        ]
        lines.append(
            f"{st['label']:>10} {st['do']:<10} {' '.join(w for w in what if w)}"
        )
    return "\n".join(lines)


def compact_cpus(cpus):
    """`0-3,8,10-11` for a CPU list."""
    cpus, runs = sorted(cpus), []
    for c in cpus:
        if runs and c == runs[-1][1] + 1:
            runs[-1][1] = c
        else:
            runs.append([c, c])
    return ",".join(f"{a}" if a == b else f"{a}-{b}" for a, b in runs)


def under_lock(args, argv):
    """Run this command again under the lock: exclusive, or shared with
    `--threads`'s slots and `--mem` GB for `--shared-host`."""
    hold = ["run"]
    if args.shared_host:
        hold += [
            "--slots",
            str(args.threads or len(_allowed_cpus())),
            "--mem",
            f"{args.mem:g}",
        ]
    cmd = [
        sys.executable,
        str(args.lock),
        *hold,
        "--",
        sys.executable,
        str(Path(__file__).resolve()),
        *argv,
    ]
    print("release_timing: taking the heavy lock: " + " ".join(cmd), flush=True)
    return subprocess.call(cmd)


def cmd_run(args, argv=()):
    check_args(args)
    cpus, threads = pinning(args.cpus, args.threads, _allowed_cpus())
    if args.dry_run:
        print(plan_text(plan(args, cpus, threads)))
        return 0
    problem = comparison_host_problem()
    if problem:
        raise SystemExit(
            f"release_timing: {problem} (--dry-run lists the plan anywhere)"
        )
    hold = None
    if not args.no_lock:
        lock = load_lock(args.lock)
        held = lock.held()
        if held is None:
            return under_lock(args, list(argv))
        hold = hold_kind(held, lock.CAPACITY_SLOTS)
        if hold != "exclusive" and not args.shared_host:
            raise SystemExit(
                f"release_timing: inside a shared hold ({held[0]} of {lock.CAPACITY_SLOTS} "
                "slots); timings need an exclusive one, or --shared-host to label them"
            )
    if hasattr(os, "sched_setaffinity"):
        os.sched_setaffinity(0, cpus)  # every stage inherits it
    args.threads = threads
    out = Path(args.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    (release, new), (previous, old) = args.release, args.previous
    result = {
        "issue": 407,
        "release": release,
        "previous": previous,
        "host": args.host_label or platform.node(),
        "host_node": platform.node(),
        "hold": hold or "none (--no-lock)",
        "shared_host": bool(args.shared_host),
        "nice": os.nice(0) if hasattr(os, "nice") else None,
        "cpus": os.cpu_count(),
        "pinned_cpus": compact_cpus(cpus),
        "threads": threads,
        "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "input": (
            {"ms": str(args.ms), "config": str(args.config), "stages": args.stages}
            if args.ms
            else {"fixtures": args.fixture}
        ),
        "builds": {},
        "runs": {},
    }
    if args.set:
        result["input"]["set"] = args.set
    timing = out / "timing.json"

    def save():
        timing.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")

    # The previous release first, then this one, each `--pairs` times.
    order = [(previous, old), (release, new)] * args.pairs
    for k, (version, snel_cli) in enumerate(order):
        result["builds"].setdefault(
            version, {"snel_cli": snel_cli, **snel_version(snel_cli)}
        )
        label = version if args.pairs == 1 else f"{version}-{k // 2 + 1}"
        if args.ms:
            rec = run_ms(label, snel_cli, args, out)
        else:
            rec = {
                fx: run_fixture(label, snel_cli, fx, args, out) for fx in args.fixture
            }
        result["runs"][label] = {"version": version, "result": rec}
        save()
    if args.results:
        dest = Path(args.results) / f"{release}.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
        print(f"wrote {dest}")
    rows = receipt(result)
    (out / "tool-timings-rows.md").write_text(rows + "\n", encoding="utf-8")
    print(table(result))
    print(rows)
    return 0


def _stage_rows(rec):
    """(input, stage, record) of one run's result."""
    if "stages" in rec:
        for stage, got in rec["stages"].items():
            yield "MS", stage, got
    else:
        for fixture, fx in rec.items():
            for stage, got in fx["stages"].items():
                yield fixture, stage, got


def _median(values):
    values = sorted(v for v in values if v is not None)
    if not values:
        return None
    mid = len(values) // 2
    return values[mid] if len(values) % 2 else (values[mid - 1] + values[mid]) / 2


def _fmt(value, digits=1):
    return "–" if value is None else f"{value:,.{digits}f}"


def table(result):
    """The CHANGELOG table of a `run` result: per input and stage, the median
    wall of each build over its runs, the ratio, and CPU and peak RSS."""
    release, previous = result["release"], result["previous"]
    cells = {}
    for run in result["runs"].values():
        for where, stage, got in _stage_rows(run["result"]):
            if got.get("rc"):
                continue
            c = cells.setdefault((where, stage), {})
            for key in ("seconds", "cpu_seconds", "max_rss_gb"):
                c.setdefault((run["version"], key), []).append(got.get(key))
    lines = [
        (
            f"| input | stage | {previous} wall s | {release} wall s | {release} / {previous} "
            f"| CPU s {previous} → {release} | peak RSS GB {previous} → {release} |"
        ),
        "| --- | --- | ---: | ---: | ---: | --- | --- |",
    ]
    for (where, stage), c in cells.items():
        m = {key: _median(v) for key, v in c.items()}
        a, b = m.get((previous, "seconds")), m.get((release, "seconds"))
        ratio = f"{b / a:.2f}" if a and b is not None else "–"
        lines.append(
            f"| {where} | {stage} | {_fmt(a)} | {_fmt(b)} | {ratio} | "
            f"{_fmt(m.get((previous, 'cpu_seconds')), 0)} → "
            f"{_fmt(m.get((release, 'cpu_seconds')), 0)} | "
            f"{_fmt(m.get((previous, 'max_rss_gb')), 2)} → "
            f"{_fmt(m.get((release, 'max_rss_gb')), 2)} |"
        )
    host = result.get("host")
    lines.append("")
    lines.append(
        f"Host {host}, {result.get('threads') or 'default'} threads, "
        f"{result.get('date')}; `research/results/release-timing/{release}.json`."
    )
    return "\n".join(lines)


def receipt(result):
    """The `research/tool-timings.md` rows of a `run` result: one per run
    and stage, with the host, hold, niceness, threads and pinned CPUs."""
    release = result["release"]
    shared = result.get("shared_host") or result.get("hold") != "exclusive"
    how = [
        f"**host {result.get('host')}**",
        "shared host" if shared else "exclusive",
        f"`heavy_lock.py` hold {result.get('hold')}",
    ]
    if result.get("nice") is not None:
        how.append(f"nice {result['nice']}")
    how.append(f"{result.get('threads') or 'default'} threads")
    if result.get("pinned_cpus"):
        how.append(f"CPUs {result['pinned_cpus']}")
    how = ", ".join(how)
    date = str(result.get("date", ""))[:10]
    inp = result.get("input") or {}
    rows = []
    for label, run in result["runs"].items():
        built = (result.get("builds") or {}).get(run["version"]) or {}
        commit = built.get("commit")
        name = f"snelkat {run['version']}" + (f" ({commit[:8]})" if commit else "")
        for where, stage, got in _stage_rows(run["result"]):
            what = Path(inp["ms"]).name if where == "MS" and inp.get("ms") else where
            wall = (
                "failed" if got.get("seconds") is None else f"{got['seconds']:,.1f} s"
            )
            if got.get("rc"):
                wall += f" (exit {got['rc']})"
            if got.get("cpu_seconds") is not None:
                wall += f"; CPU {got['cpu_seconds']:,.0f} s"
            rss = (
                "-" if got.get("max_rss_gb") is None else f"{got['max_rss_gb']:.2f} GB"
            )
            rows.append(
                f"| {date} | release-timing #407 ({label}): {name} `{stage}` ({how}) "
                f"| {what} | {wall} | {rss} | "
                f"`research/results/release-timing/{release}.json` |"
            )
    return "\n".join(rows)


def cmd_receipt(args):
    result = json.loads(Path(args.json).read_text(encoding="utf-8"))
    print(receipt(result))
    return 0


def cmd_table(args):
    result = json.loads(Path(args.json).read_text(encoding="utf-8"))
    print(table(result))
    return 0


def cmd_install(args):
    """A venv with `snelkat==VERSION` from PyPI (or `--wheel`) and PyYAML,
    for `run --previous VERSION=<venv>/bin/snel`; up to 0.6.0 the distribution
    and its command were `rang-core`."""
    venv = Path(args.venv).expanduser()
    if venv.exists():
        raise SystemExit(f"release_timing: {venv} exists")
    subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
    bindir = venv / ("Scripts" if os.name == "nt" else "bin")
    pip = [str(bindir / "python"), "-m", "pip", "install", "-q"]
    old = tuple(int(n) for n in args.version.split(".")) < (0, 7, 0)
    dist, command = ("rang-core", "rang-core") if old else ("snelkat", "snel")
    subprocess.run(
        [*pip, args.wheel or f"{dist}=={args.version}", "pyyaml"], check=True
    )
    exe = bindir / (f"{command}.exe" if os.name == "nt" else command)
    print(f"{args.version}={exe}")
    return 0


def parser():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run", help="time both builds on one input")
    r.add_argument("--release", type=build, required=True, help="VERSION=SNEL")
    r.add_argument("--previous", type=build, required=True, help="VERSION=SNEL")
    r.add_argument("--ms", help="the full-size MS (copied per build)")
    r.add_argument("--config", help="the run's configuration, with --ms")
    r.add_argument("--stages", nargs="+", default=list(STAGES), choices=STAGES)
    r.add_argument("--fixture", action="append", help="a dev fixture (repeatable)")
    r.add_argument("--fixtures", help="tools/dev_bench.py --fixtures")
    r.add_argument("--threads", type=int, help="RAYON_NUM_THREADS and OMP_NUM_THREADS")
    r.add_argument("--pairs", type=int, default=1, help="previous-release pairs")
    r.add_argument("--out", required=True, help="the run root (MS copies, logs)")
    r.add_argument(
        "--results",
        default=str(RESULTS),
        help="where <release>.json goes ('' for nowhere)",
    )
    r.add_argument("--keep", action="store_true", help="keep the MS copies")
    r.add_argument("--set", choices=sorted(SETS), help="a named full-size timing set")
    r.add_argument(
        "--cpus", help="CPUs to pin to: 0-17,20 or node0 (default: --threads)"
    )
    r.add_argument(
        "--host-label", help="the host's name in receipts (default: hostname)"
    )
    r.add_argument("--lock", default=str(LOCK), help="the heavy_lock.py to hold")
    r.add_argument(
        "--shared-host",
        action="store_true",
        help="accept a shared hold (labelled 'shared host'); needs --mem",
    )
    r.add_argument("--mem", type=float, help="GB for a --shared-host hold")
    r.add_argument(
        "--quota-keep-gb",
        type=float,
        default=440.0,
        help="GB kept below the user quota's hard limit (nash: 9,800 of 10,240)",
    )
    r.add_argument("--no-lock", action="store_true", help="no hold (tests only)")
    r.add_argument("--dry-run", action="store_true", help="list the plan and stop")
    r.set_defaults(func=cmd_run)
    t = sub.add_parser("table", help="the CHANGELOG table of a result")
    t.add_argument("json")
    t.set_defaults(func=cmd_table)
    c = sub.add_parser("receipt", help="the research/tool-timings.md rows of a result")
    c.add_argument("json")
    c.set_defaults(func=cmd_receipt)
    i = sub.add_parser("install", help="a venv with a released snelkat")
    i.add_argument("version")
    i.add_argument("--venv", required=True)
    i.add_argument("--wheel", help="a wheel file instead of PyPI")
    i.set_defaults(func=cmd_install)
    return p


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    args = parser().parse_args(argv)
    if args.command == "run":
        if args.pairs < 1:
            raise SystemExit("release_timing: --pairs is at least 1")
        return cmd_run(args, argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
