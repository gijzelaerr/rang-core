# SPDX-License-Identifier: MIT
"""Full-size timings of a release against the one before it (issue #407).

The release checklist runs this once per release, in one exclusive night hold
on nash, so that the release notes give measured full-size times (every
figure since 0.4.0 came from cuts). Two builds, `--release VERSION=RANG_CORE`
and `--previous VERSION=RANG_CORE` (each a `rang-core` executable, usually a
venv's; `install` makes one), run on the same input one after the other:

- `--ms MS --config CONFIG`: the full run (UHF gate run D when its MS is
  staged). The MS is copied into `<out>/<version>/` for each build (flag,
  calibrate, apply and selfcal write in place), each stage of `--stages` runs
  with `rang-core <stage> CONFIG COPY --run-dir RUN` and `RANG_PROFILE=1`, and
  the copy is deleted before the next build (`--keep` keeps it), so the disk
  needs room for one copy, which is checked first.
- `--fixture NAME` (repeatable; e.g. dev-img-3k and dev-cal, the D imaging
  and calibrator cuts) when D is not staged: `tools/dev_bench.py NAME` per
  build, the same configuration for both.

Per stage the record holds the wall seconds, exit code, CPU seconds of the
stage's processes and peak RSS (`tools/dev_bench.py`'s measure, `/usr/bin/time
-v` on Linux), and from the run directory: the stage's `seconds` in
`state.json`, its `RANG_PROFILE` file (`profile/<stage>.json`, from 0.7.0),
calibrate's per-term timers (`calibrate/summary.json` steps, issue #312) and
GeMClean's phase seconds (`*-report.json` under `image/` and `selfcal/`).
Outputs are not compared: a release changes results, which its notes list.

    python tools/release_timing.py install 0.6.0 --venv ~/Build/tmp/rt/venv-0.6.0
    python3 ~/Github/rang/tools/heavy_lock.py run --slots all -- \\
      python tools/release_timing.py run --release 0.7.0=<venv>/bin/rang-core \\
        --previous 0.6.0=<venv>/bin/rang-core --ms <D.ms> --config <uhf-dev.yaml> \\
        --threads 32 --out ~/rang-data/outputs/<date>-release-timing-0.7.0
    python tools/release_timing.py table research/results/release-timing/0.7.0.json

`run` writes `<out>/timing.json` as it goes and, at the end,
`research/results/release-timing/<release>.json` (`--results`); `table` prints
the CHANGELOG table from it. Nothing here changes a code path: the harness
only reads what the stages write.
"""

from __future__ import annotations

import argparse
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


def build(spec):
    """`VERSION=RANG_CORE` as (version, path)."""
    version, sep, path = spec.partition("=")
    if not sep or not version or not path:
        raise argparse.ArgumentTypeError(f"{spec!r}: give VERSION=PATH-TO-RANG-CORE")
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


def room_for(src, dest_dir):
    """None when `dest_dir`'s file system holds a copy of `src` plus
    MARGIN, else the message."""
    need = tree_bytes(src) * (1 + MARGIN)
    dest_dir.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(dest_dir).free
    if free < need:
        return (
            f"{dest_dir} has {free / GIB:.1f} GiB free; a copy of {src} needs "
            f"{need / GIB:.1f} GiB with {MARGIN:.0%} margin"
        )
    return None


def _json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def stage_details(run_dir, stage):
    """What the run directory says about `stage`: `state.json`'s status and
    seconds, the RANG_PROFILE CPU and memory, calibrate's per-term seconds and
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


def rang_version(rang_core):
    """`rang.__version__` and the build's commit as the build reports them."""
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import dev_bench
    finally:
        sys.path.pop(0)
    python = dev_bench._python_of(rang_core)
    got = subprocess.run(
        [python, "-c", "import rang; print(rang.__version__)"],
        capture_output=True,
        text=True,
        check=False,
    )
    return {
        "python": python,
        "version": got.stdout.strip() or None,
        "commit": dev_bench._commit(rang_core),
    }


def run_ms(version, rang_core, args, out):
    """One build on a copy of the MS: each stage timed, the copy removed."""
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import dev_bench
    finally:
        sys.path.pop(0)
    src = Path(args.ms)
    where = out / version
    problem = room_for(src, where)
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
    env = dict(os.environ, RANG_PROFILE="1")
    if args.threads:
        env["RAYON_NUM_THREADS"] = env["OMP_NUM_THREADS"] = str(args.threads)
    run_dir = where / "run"
    for stage in args.stages:
        got = dev_bench.run_stage(
            rang_core,
            stage,
            Path(args.config),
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


def run_fixture(version, rang_core, fixture, args, out):
    """One build on a dev fixture through tools/dev_bench.py."""
    where = out / version / fixture
    cmd = [
        sys.executable,
        str(ROOT / "tools" / "dev_bench.py"),
        fixture,
        "--out",
        str(where),
        "--rang-core",
        rang_core,
    ]
    if args.threads:
        cmd += ["--threads", str(args.threads)]
    if args.fixtures:
        cmd += ["--fixtures", args.fixtures]
    env = dict(os.environ, RANG_PROFILE="1")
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


def cmd_run(args):
    out = Path(args.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    (release, new), (previous, old) = args.release, args.previous
    if release == previous:
        raise SystemExit("release_timing: --release and --previous name one version")
    if bool(args.ms) == bool(args.fixture):
        raise SystemExit("release_timing: give --ms with --config, or --fixture")
    if args.ms and not args.config:
        raise SystemExit("release_timing: --ms needs --config")
    result = {
        "issue": 407,
        "release": release,
        "previous": previous,
        "host": platform.node(),
        "cpus": os.cpu_count(),
        "threads": args.threads,
        "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "input": (
            {"ms": str(args.ms), "config": str(args.config), "stages": args.stages}
            if args.ms
            else {"fixtures": args.fixture}
        ),
        "builds": {},
        "runs": {},
    }
    timing = out / "timing.json"

    def save():
        timing.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")

    # The previous release first, then this one, each `--pairs` times.
    order = [(previous, old), (release, new)] * args.pairs
    for k, (version, rang_core) in enumerate(order):
        result["builds"].setdefault(
            version, {"rang_core": rang_core, **rang_version(rang_core)}
        )
        label = version if args.pairs == 1 else f"{version}-{k // 2 + 1}"
        if args.ms:
            rec = run_ms(label, rang_core, args, out)
        else:
            rec = {
                fx: run_fixture(label, rang_core, fx, args, out) for fx in args.fixture
            }
        result["runs"][label] = {"version": version, "result": rec}
        save()
    if args.results:
        dest = Path(args.results) / f"{release}.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
        print(f"wrote {dest}")
    print(table(result))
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


def cmd_table(args):
    result = json.loads(Path(args.json).read_text(encoding="utf-8"))
    print(table(result))
    return 0


def cmd_install(args):
    """A venv with `rang-core==VERSION` from PyPI (or `--wheel`) and PyYAML,
    for `run --previous VERSION=<venv>/bin/rang-core`."""
    venv = Path(args.venv).expanduser()
    if venv.exists():
        raise SystemExit(f"release_timing: {venv} exists")
    subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
    bindir = venv / ("Scripts" if os.name == "nt" else "bin")
    pip = [str(bindir / "python"), "-m", "pip", "install", "-q"]
    subprocess.run(
        [*pip, args.wheel or f"rang-core=={args.version}", "pyyaml"], check=True
    )
    exe = bindir / ("rang-core.exe" if os.name == "nt" else "rang-core")
    print(f"{args.version}={exe}")
    return 0


def parser():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run", help="time both builds on one input")
    r.add_argument("--release", type=build, required=True, help="VERSION=RANG_CORE")
    r.add_argument("--previous", type=build, required=True, help="VERSION=RANG_CORE")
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
    r.set_defaults(func=cmd_run)
    t = sub.add_parser("table", help="the CHANGELOG table of a result")
    t.add_argument("json")
    t.set_defaults(func=cmd_table)
    i = sub.add_parser("install", help="a venv with a released rang-core")
    i.add_argument("version")
    i.add_argument("--venv", required=True)
    i.add_argument("--wheel", help="a wheel file instead of PyPI")
    i.set_defaults(func=cmd_install)
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    if args.command == "run" and args.pairs < 1:
        raise SystemExit("release_timing: --pairs is at least 1")
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
