# SPDX-License-Identifier: MIT
"""Time the pipeline stages on a dev fixture and write JSON.

docs/agents/dev-fixtures.md. The fixture (tools/dev_fixtures.py) is read
only; this copies its MS into `--out`, writes the fixture's configuration
there (UHF gate run D's `uhf-dev.yaml` with the fixture's overrides below),
runs each stage with `snel <stage> CONFIG MS --run-dir RUN`, and writes
`<out>/bench.json`: per stage the wall time, exit code, peak RSS (Linux,
through /usr/bin/time -v) and the SHA-256 of every file the stage wrote in
its run directory, and of every file of the MS copy after the stage (the
flag, apply and selfcal stages write there) and of its flag versions
(`<ms>.flagversions`, the save time in version names left out); a JSON report is hashed without
its wall times, dates, hosts and time-stamped names (`VOLATILE`). `bench.json` also records the
`SNEL_*` environment and the extension's git commit, so two arms of one
build (say `SNEL_PREDICT_METHOD=direct`) are told apart. `--expect OLD.json` compares those hashes with an earlier
run (the other arm: main or a branch) and lists the differences, then each
stage's wall, CPU and I/O wait in both runs.

Per stage (issue #494, Linux) `bench.json` also holds the CPU seconds of
the stage's processes and an `io` record: the seconds its cgroup and the
host stalled on I/O (PSI `io.pressure`, `some` and `full`), the sampled
seconds with one of its threads in D state (`d_state_seconds`) and with no
thread running as well (`io_stall_seconds`), the GB it read and wrote, and
the host's dirty plus writeback memory at its start and end. A stage that
waited more than 2 s and 10 % of its wall gets a `note`: its wall is not a
CPU-bound timing. `--sync` flushes the file system (`sync -f`) after the
copy and before each stage, timed as `sync_before_seconds` outside the
stage, so that no stage pays for an earlier one's writeback. None of this
changes a hash.

    python tools/dev_bench.py dev-cal --out ~/Build/tmp/<date>-<what>/main
    python tools/dev_bench.py dev-cal --out ... --expect .../main/bench.json

Run it under the heavy lock with honest figures, for example on nash:
`python3 ~/Github/rang/tools/heavy_lock.py run --slots 8 --mem 48 -- nice -n 19
ionice -c3 <venv>/bin/python tools/dev_bench.py dev-cal --threads 8 ...`.
`snel` is the one on PATH or `--snel-cli`; its Python needs PyYAML.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

FIXTURES = Path.home() / "rang-data/dev-fixtures"
D_CFG = Path.home() / "rang-data/outputs/uhf-gate-20261126/D/cfg"

# Overrides of D's uhf-dev.yaml per fixture, and the stages run.
CONFIGS = {
    "dev-smoke": {
        "stages": ["flag", "calibrate", "apply", "image", "selfcal"],
        "set": {
            "image.size": [1536, 1536],
            "image.scale": "6asec",
            "image.average_channels": 1,
            # joined channels kept, two of them (with F applied, output
            # channel 0 had no weighted visibilities at 4 and at 2)
            "image.channels_out": 2,
            "selfcal.rounds": 1,
            # one term per round: D's first (phase) term
            "selfcal.terms": [{"type": "Sp", "solint": 120}],
        },
        # The whole calibrate chain, Df included (df-gauge fixed its gauge).
        # The target is applied without F: Gsec does not converge on
        # J1609+2641's scan 3, Asec then leaves 5.5 % of that scan, F flags
        # 57 of 63 antennas there, and linear interpolation flags 98.5 % of
        # the target (research/run-speed.md section 8; main and v0.4.0).
        "apply_drop": ["F"],
    },
    # dev-smoke with D's own two selfcal rounds (Sp then Sa), so that round
    # 2's kept average and an image of round 1's output run
    # (research/p9-selfcal-io.md): the same fixture.
    "dev-smoke-2r": {
        "fixture": "dev-smoke",
        "stages": ["flag", "calibrate", "apply", "image", "selfcal"],
        "set": {
            "image.size": [1536, 1536],
            "image.scale": "6asec",
            "image.average_channels": 1,
            "image.channels_out": 2,
        },
        "apply_drop": ["F"],
    },
    # dev-smoke with its one selfcal round an Sd solve (CARACal's Fslope)
    # instead of Sp (issue #492): the delay_and_offset kernel and, at the
    # `selfcal.solver_flags` default (`auto`: quartical when every term is
    # Sd), the mad_flags pass and its FLAG write. D's `average_time: true`
    # is refused with an Sd term (Sd solves every sample), so it is off.
    "dev-smoke-sd": {
        "fixture": "dev-smoke",
        "stages": ["flag", "calibrate", "apply", "image", "selfcal"],
        "set": {
            "image.size": [1536, 1536],
            "image.scale": "6asec",
            "image.average_channels": 1,
            "image.channels_out": 2,
            "selfcal.rounds": 1,
            "selfcal.terms": [{"type": "Sd", "solint": 120}],
            "selfcal.average_time": False,
        },
        "apply_drop": ["F"],
    },
    # dev-smoke's MS and settings with the field in the target's images
    # (research/dev-smoke-source.md): the strategy's static mask on every
    # baseline, not only `uvrange: "0~700"` (the averaged cut's sum_threshold
    # leaves GSM-900 on the longer ones), so Gsec and F solve, and D's whole
    # target chain, F included.
    "dev-smoke-sky": {
        "fixture": "dev-smoke",
        "stages": ["flag", "calibrate", "apply", "image", "selfcal"],
        "set": {
            "image.size": [1536, 1536],
            "image.scale": "6asec",
            "image.average_channels": 1,
            "image.channels_out": 2,
            "selfcal.rounds": 1,
            "selfcal.terms": [{"type": "Sp", "solint": 120}],
        },
        "static_mask_all_baselines": True,
    },
    # dev-smoke-sky with its one selfcal round an Sd solve (issue #520):
    # dev-smoke-sd's selfcal settings on the configuration whose target
    # images hold the field, so the delay_and_offset solve has a model to
    # converge on and reports a converged_fraction that a change to the
    # solver's convergence moves. `average_time` off as in dev-smoke-sd.
    "dev-smoke-sky-sd": {
        "fixture": "dev-smoke",
        "stages": ["flag", "calibrate", "apply", "image", "selfcal"],
        "set": {
            "image.size": [1536, 1536],
            "image.scale": "6asec",
            "image.average_channels": 1,
            "image.channels_out": 2,
            "selfcal.rounds": 1,
            "selfcal.terms": [{"type": "Sd", "solint": 120}],
            "selfcal.average_time": False,
        },
        "static_mask_all_baselines": True,
    },
    "dev-cal": {
        "stages": ["calibrate"],
        "set": {"calibrate.model": {"source": "column", "column": "MODEL_DATA"}},
    },
    "dev-img-3k": {
        "stages": ["image"],
        # 8 output channels at 3,072^2 do not fit the default 8 GiB (#71).
        "set": {
            "image.size": [3072, 3072],
            "image.average_channels": 1,
            "data.memory_limit_gb": 24,
        },
    },
}

# Files whose bytes change from run to run whatever the code does.
UNHASHED = {"table.lock", "state.json", "receipt.json"}


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    return h.hexdigest()


# Keys of a stage's JSON reports that hold wall times, dates, hosts, names
# made from the time (`flag_version`) or measured memory; hashed without
# them, and without the hashes of other JSON reports (`files`). `io` holds a
# step's read and write counts (issue #312, `snel.core_profile`), which an
# I/O change alters without changing a result.
VOLATILE = re.compile(
    r"(seconds|_utc|elapsed|_bytes$|(^|_)(started|finished|created)$|^(date|host|pid)$"
    r"|_version$|\.json$|^io$)"
)

# Keys of gemclean's `memory_estimate` (and its `inputs` and `phases`) made
# from the resident memory measured at the check, which changes run to run:
# the estimate, the phases' bytes and, with -multiscale, the cache budget and
# the channels at once planned from it (core/src/gemclean/memlimit.rs,
# `Estimate::to_json`, and cli.rs, `check_memory_multiscale`; the same keys
# as tests/test_gemclean_report_determinism.py leaves out). Generic names
# such as `bytes`, so only inside `memory_estimate`.
MEMORY_ESTIMATE_VOLATILE = frozenset(
    ("bytes", "gib", "resident", "resident_peak", "cache_hold", "channels_at_once")
)


def _stable(value, out=None, in_estimate=False):
    """`value` without `VOLATILE` keys (and, inside a `memory_estimate`,
    without `MEMORY_ESTIMATE_VOLATILE` keys), the arm's directory `out` (a
    str) written as `<out>` in strings."""
    if isinstance(value, dict):
        return {
            k: _stable(v, out, in_estimate or k == "memory_estimate")
            for k, v in value.items()
            if not VOLATILE.search(k)
            and not (in_estimate and k in MEMORY_ESTIMATE_VOLATILE)
        }
    if isinstance(value, list):
        return [_stable(v, out, in_estimate) for v in value]
    if out and isinstance(value, str):
        return value.replace(out, "<out>")
    return value


def file_hash(path, out=None):
    """SHA-256 of a file; of a JSON file, of `_stable` of it."""
    if path.suffix == ".json":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, ValueError):
            return sha256_file(path)
        text = json.dumps(_stable(data, out), sort_keys=True)
        return hashlib.sha256(text.encode()).hexdigest()
    return sha256_file(path)


def tree_hashes(root, out=None):
    """`file_hash` of every file under `root`; `out` as in `_stable`."""
    hashes = {}
    if not root.exists():
        return hashes
    for p in sorted(root.rglob("*")):
        if p.is_file() and p.name not in UNHASHED and not p.name.endswith(".log"):
            hashes[str(p.relative_to(root)).replace(os.sep, "/")] = file_hash(p, out)
    return hashes


# A stage's flag version is named after the time it was saved
# (`snel_<stage>_<UTC time>`, core_pipeline._version_name); the name is in
# the version's directory, its table.dat and FLAG_VERSION_LIST.
VERSION_TIME = re.compile(rb"((?:snel|rang)_[a-z0-9_]+?_)\d{8}T\d{6}Z")


def _untimed(match):
    return match.group(1) + b"<time>"


def flagversion_hashes(ms, out=None):
    """SHA-256 of every file under `<ms>.flagversions` (issue #457), with
    the save time in version names written as `<time>` in paths and bytes,
    so two runs of one stage compare; the write-back journal
    (`snel-writeback.json`) as `file_hash` hashes JSON, without its pid,
    host and times, and with the version name untimed; `out` as in
    `_stable`."""
    root = ms.with_name(ms.name + ".flagversions")
    hashes = {}
    if not root.exists():
        return hashes
    for p in sorted(root.rglob("*")):
        if p.is_file() and p.name not in UNHASHED:
            rel = str(p.relative_to(root)).replace(os.sep, "/")
            rel = VERSION_TIME.sub(_untimed, rel.encode()).decode()
            if p.suffix == ".json":
                data = json.loads(p.read_text(encoding="utf-8"))
                text = json.dumps(_stable(data, out), sort_keys=True).encode()
                text = VERSION_TIME.sub(_untimed, text)
                hashes[rel] = hashlib.sha256(text).hexdigest()
                continue
            if p.stat().st_size > 1 << 20:  # tile data: no names in it
                hashes[rel] = sha256_file(p)
                continue
            data = VERSION_TIME.sub(_untimed, p.read_bytes())
            hashes[rel] = hashlib.sha256(data).hexdigest()
    return hashes


def mask_all_baselines(strategy, path):
    """Write `strategy` to `path` without its one `uvrange` line (the static
    mask's), so that the mask applies to every baseline."""
    text, n = re.subn(r"(?m)^ *uvrange:.*\n", "", strategy.read_text())
    if n != 1:
        raise ValueError(f"{strategy}: {n} uvrange lines, expected the mask's one")
    with open(path, "w", newline="\n") as f:
        f.write(text)
    return path


def configure(name, d_cfg, out, extra=None):
    """Write the fixture's configuration into `out`; `extra` adds overrides
    (`--set`, after the fixture's own) for one arm."""
    import yaml

    spec = dict(CONFIGS[name])
    cfg = yaml.safe_load((d_cfg / "uhf-dev.yaml").read_text())
    strategy = d_cfg / cfg["flag"]["strategy"]
    if spec.get("static_mask_all_baselines"):
        strategy = mask_all_baselines(strategy, out / f"{name}-strategy.yaml")
    cfg["flag"]["strategy"] = str(strategy)
    sets = {**spec["set"], **(extra or {})}
    for key, value in sets.items():
        node = cfg
        *path, last = key.split(".")
        for k in path:
            node = node.setdefault(k, {})
        node[last] = copy.deepcopy(value)
    for key, names in spec.get("drop", {}).items():
        node = cfg
        *path, last = key.split(".")
        for k in path:
            node = node[k]
        node[last] = [t for t in node[last] if t.get("name") not in names]
    dropped = [n for names in spec.get("drop", {}).values() for n in names]
    dropped += spec.get("apply_drop", [])
    if dropped:
        names = set(dropped)
        # from every apply target, with its aligned per-table lists
        for target in cfg.get("apply", {}).get("targets", []):
            keep = [i for i, t in enumerate(target["tables"]) if t not in names]
            for k in ("tables", "gainfield", "interp"):
                if k in target:
                    target[k] = [target[k][i] for i in keep]
    cfg["run"]["stages"] = list(spec["stages"])
    path = out / f"{name}.yaml"
    path.write_text(
        f"# tools/dev_bench.py: {d_cfg / 'uhf-dev.yaml'} with {sets}\n"
        + yaml.safe_dump(cfg, sort_keys=False)
    )
    return path, spec["stages"]


def writable(path):
    for root, dirs, files in os.walk(path):
        for n in dirs + files:
            p = os.path.join(root, n)
            os.chmod(p, os.stat(p).st_mode | stat.S_IWUSR)
    os.chmod(path, os.stat(path).st_mode | stat.S_IWUSR)


# Per-stage I/O figures (issue #494): a stage's wall time can grow by tens
# of seconds at equal CPU when it waits on the disk (another job's I/O, or
# writeback of pages dirtied before it; nash's /home is one rotational disk
# under mq-deadline, where `ionice -c3` requests wait behind other classes).
# Linux only; None elsewhere or when the kernel does not expose a figure.
def _read(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return None


def _pressure(path):
    """`some` and `full` totals (seconds) of a PSI file, or None."""
    text = _read(path) if path else None
    if not text:
        return None
    out = {}
    for line in text.splitlines():
        kind, *fields = line.split()
        for f in fields:
            if f.startswith("total="):
                out[kind] = int(f[6:]) / 1e6
    return out or None


def _cgroup_io_pressure():
    """This process's cgroup (v2) `io.pressure`, which the stage runs in."""
    text = _read("/proc/self/cgroup")
    for line in (text or "").splitlines():
        if line.startswith("0::"):
            path = Path("/sys/fs/cgroup") / line[3:].lstrip("/") / "io.pressure"
            return str(path) if path.exists() else None
    return None


def _meminfo_gb(*keys):
    text = _read("/proc/meminfo")
    if not text:
        return None
    vals = {}
    for line in text.splitlines():
        k, _, v = line.partition(":")
        if k in keys:
            vals[k] = int(v.split()[0]) / 1048576  # kB -> GB
    return round(sum(vals.values()), 2) if vals else None


def _proc_io():
    """read_bytes and write_bytes of this process and its reaped children
    (the kernel adds a reaped child's I/O to its parent's)."""
    text = _read("/proc/self/io")
    if not text:
        return None
    vals = dict(line.split(": ") for line in text.splitlines() if ": " in line)
    return {k: int(vals[k]) for k in ("read_bytes", "write_bytes") if k in vals}


def _children_cpu():
    try:
        import resource
    except ImportError:  # Windows
        return None
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    return r.ru_utime + r.ru_stime


def host_load():
    """One-, five- and fifteen-minute load averages just before the first stage."""
    try:
        return os.getloadavg()
    except (AttributeError, OSError):
        return None


def _descendants(pid):
    """`pid` and its descendants (Linux `children` files)."""
    pids, todo = [], [pid]
    while todo:
        p = todo.pop()
        pids.append(p)
        for tid in (
            os.listdir(f"/proc/{p}/task") if os.path.isdir(f"/proc/{p}/task") else ()
        ):
            kids = _read(f"/proc/{p}/task/{tid}/children")
            todo.extend(int(k) for k in (kids or "").split())
    return pids


class _StateSampler:
    """Samples the states of every thread of a process tree every `dt`
    seconds: the time with a thread in D (uninterruptible, mostly disk
    waits and dirty-page throttling) and with no thread running at all."""

    def __init__(self, pid, dt=0.2):
        import threading

        self.pid, self.dt = pid, dt
        self.samples = self.d_any = self.d_stall = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        while not self._stop.wait(self.dt):
            states = []
            try:
                for p in _descendants(self.pid):
                    for tid in os.listdir(f"/proc/{p}/task"):
                        stat = _read(f"/proc/{p}/task/{tid}/stat")
                        if stat:
                            states.append(stat.rpartition(")")[2].split()[0])
            except OSError:
                continue  # a process exited between the reads
            if not states:
                continue
            self.samples += 1
            if "D" in states:
                self.d_any += 1
                if "R" not in states:
                    self.d_stall += 1

    def stop(self):
        self._stop.set()
        self._thread.join()
        if not self.samples:
            return {}
        return {
            "d_state_seconds": round(self.d_any * self.dt, 1),
            "io_stall_seconds": round(self.d_stall * self.dt, 1),
        }


def sync_fs(path):
    """Flush the dirty pages of `path`'s file system (`sync -f`, syncfs),
    else of every file system; seconds taken, or None (Windows)."""
    t0 = time.time()
    if shutil.which("sync"):
        rc = subprocess.run(["sync", "-f", str(path)], check=False).returncode
        if rc:
            subprocess.run(["sync"], check=False)
    elif hasattr(os, "sync"):
        os.sync()
    else:
        return None
    return round(time.time() - t0, 1)


def run_stage(snel_cli, stage, config, ms, run_dir, log, env):
    cmd = [snel_cli, stage, str(config), str(ms), "--run-dir", str(run_dir)]
    timev = Path("/usr/bin/time")
    tfile = log.with_suffix(".time")
    if timev.exists():
        cmd = [str(timev), "-v", "-o", str(tfile), *cmd]
    cg = _cgroup_io_pressure()
    dirty0 = _meminfo_gb("Dirty", "Writeback")
    io0, cpu0 = _proc_io(), _children_cpu()
    host0, cg0 = _pressure("/proc/pressure/io"), _pressure(cg)
    t0 = time.time()
    with open(log, "w") as f:
        proc = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, env=env)
        sampler = _StateSampler(proc.pid) if os.path.isdir("/proc/self/task") else None
        rc = proc.wait()
    wall = time.time() - t0
    host1, cg1 = _pressure("/proc/pressure/io"), _pressure(cg)
    io1, cpu1 = _proc_io(), _children_cpu()
    rss = None
    if tfile.exists():
        for line in tfile.read_text().splitlines():
            if "Maximum resident set size" in line:
                rss = int(line.split(":")[1]) / 1048576  # kB -> GB
    rec = {"rc": rc, "seconds": round(wall, 1), "max_rss_gb": rss and round(rss, 2)}
    rec["cpu_seconds"] = round(cpu1 - cpu0, 1) if cpu0 is not None else None
    rec["io"] = io = {}
    if sampler:
        io.update(sampler.stop())
    for name, a, b in (("cgroup", cg0, cg1), ("host", host0, host1)):
        for kind in ("some", "full"):
            if a and b and kind in a and kind in b:
                io[f"{name}_io_{kind}_seconds"] = round(b[kind] - a[kind], 1)
    if io0 and io1:
        for k in ("read_bytes", "write_bytes"):
            io[k.replace("_bytes", "_gb")] = round((io1[k] - io0[k]) / 1e9, 2)
    io["dirty_gb_at_start"] = dirty0
    io["dirty_gb_at_end"] = _meminfo_gb("Dirty", "Writeback")
    return rec


def io_note(stage, rec):
    """A line naming a stage whose wall time holds a disk wait, or None:
    the stage's own I/O stall (its cgroup's PSI `some`, else the sampled
    D-state time) over 2 s and 10 % of its wall."""
    io = rec.get("io") or {}
    stall = io.get("cgroup_io_some_seconds", io.get("d_state_seconds"))
    if stall is None or stall <= max(2.0, 0.1 * rec["seconds"]):
        return None
    return (
        f"note: {stage} waited {stall} s of its {rec['seconds']} s on I/O "
        f"(CPU {rec.get('cpu_seconds')} s, host I/O pressure "
        f"{io.get('host_io_some_seconds')} s, dirty at start "
        f"{io.get('dirty_gb_at_start')} GB): not a CPU-bound timing"
    )


def _python_of(snel_cli):
    """The Python beside a venv's snelkat, else this one."""
    for name in ("python", "python.exe"):
        cand = Path(snel_cli).parent / name
        if cand.exists():
            return str(cand)
    return sys.executable


# The package was `rang` up to 0.6.0: a bench of an old build still names it.
VERSION_CODE = """
try:
    import snel as package
except ImportError:
    import rang as package
print(package.__version__)
"""


def compare(new, old):
    diffs = []
    for stage, rec in new["stages"].items():
        was = old.get("stages", {}).get(stage)
        if was is None:
            diffs.append(f"{stage}: not in the expected run")
            continue
        if rec["rc"] or was["rc"]:
            diffs.append(f"{stage}: exit {was['rc']} -> {rec['rc']}")
        for key, where in (
            ("sha256", stage),
            ("ms_sha256", f"{stage} ms"),
            ("flagversions_sha256", f"{stage} flagversions"),
        ):
            a, b = rec.get(key, {}), was.get(key, {})
            for f in sorted(set(a) | set(b)):
                if a.get(f) != b.get(f):
                    diffs.append(
                        f"{where}/{f}: {b.get(f, 'absent')[:12]} -> "
                        f"{a.get(f, 'absent')[:12]}"
                    )
    return diffs


def _wait(rec):
    io = rec.get("io") or {}
    return io.get("cgroup_io_some_seconds", io.get("d_state_seconds"))


def compare_times(new, old):
    """Per stage, wall, CPU and I/O wait of the expected run and this one,
    so that a wall difference at equal CPU shows as an I/O wait."""
    lines = []
    for stage, rec in new["stages"].items():
        was = old.get("stages", {}).get(stage)
        if was is not None:
            lines.append(
                f"{stage}: wall {was['seconds']} -> {rec['seconds']} s, CPU "
                f"{was.get('cpu_seconds')} -> {rec.get('cpu_seconds')} s, I/O wait "
                f"{_wait(was)} -> {_wait(rec)} s"
            )
    return lines


def _commit(snel_cli):
    """The git commit of the checkout `snel` was built in, if any."""
    for parent in Path(snel_cli).resolve().parents:
        if (parent / ".git").exists():
            return (
                subprocess.run(
                    ["git", "-C", str(parent), "describe", "--always", "--dirty"],
                    capture_output=True,
                    text=True,
                    check=False,
                ).stdout.strip()
                or None
            )
    return None


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("fixture", choices=sorted(CONFIGS))
    p.add_argument(
        "--out", required=True, help="a new directory for the copy and results"
    )
    p.add_argument("--fixtures", default=str(FIXTURES))
    p.add_argument("--d-cfg", default=str(D_CFG), help="run D's cfg directory")
    p.add_argument("--snel-cli", default=shutil.which("snel") or "snel")
    p.add_argument("--threads", type=int, help="RAYON_NUM_THREADS and OMP_NUM_THREADS")
    p.add_argument("--stages", nargs="+", help="a subset of the fixture's stages")
    p.add_argument("--expect", help="an earlier bench.json to compare hashes with")
    p.add_argument("--keep", action="store_true", help="keep the MS copy")
    p.add_argument(
        "--sync",
        action="store_true",
        help="flush the file system's dirty pages (sync -f) after the copy and "
        "before each stage, timed apart, so that no stage pays for an earlier "
        "one's writeback",
    )
    p.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="a further configuration override (VALUE is YAML), e.g. "
        "selfcal.write_model=true or image.extra_args='[\"-multiscale-fourier-resync\"]'; recorded in bench.json",
    )
    a = p.parse_args(argv)
    import yaml

    extra = {}
    for item in a.set:
        key, _, value = item.partition("=")
        extra[key] = yaml.safe_load(value)

    fdir = Path(a.fixtures) / CONFIGS[a.fixture].get("fixture", a.fixture)
    manifest = json.loads((fdir / "manifest.json").read_text())
    out = Path(a.out).expanduser()
    out.mkdir(parents=True, exist_ok=False)
    t0 = time.time()
    ms = out / f"{a.fixture}.ms"
    shutil.copytree(manifest["ms"], ms, symlinks=True)
    writable(ms)
    copy_s = time.time() - t0
    config, stages = configure(a.fixture, Path(a.d_cfg), out, extra)
    stages = a.stages or stages
    env = dict(os.environ)
    if a.threads:
        env["RAYON_NUM_THREADS"] = env["OMP_NUM_THREADS"] = str(a.threads)
    run_dir = out / "run"
    version = subprocess.run(
        [_python_of(a.snel_cli), "-c", VERSION_CODE],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    result = {
        "schema": "snel.dev-bench",
        "fixture": a.fixture,
        "fixture_manifest": str(fdir / "manifest.json"),
        "fixture_column_sha256": manifest.get("column_sha256"),
        "host": platform.node(),
        "host_load": host_load(),
        "threads": a.threads,
        "snel_cli": a.snel_cli,
        "snel_version": version or None,
        "snel_commit": _commit(a.snel_cli),
        "env": {
            k: v for k, v in sorted(env.items()) if k.startswith(("SNEL_", "RANG_"))
        },
        "config": str(config),
        "set": extra,
        "copy_seconds": round(copy_s, 1),
        "sync": a.sync,
        "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "stages": {},
    }
    for stage in stages:
        synced = sync_fs(out) if a.sync else None
        rec = run_stage(
            a.snel_cli, stage, config, ms, run_dir, out / f"{stage}.log", env
        )
        if a.sync:
            rec["sync_before_seconds"] = synced
        rec["sha256"] = tree_hashes(run_dir / stage, str(out))
        t1 = time.time()
        rec["ms_sha256"] = tree_hashes(ms)
        rec["flagversions_sha256"] = flagversion_hashes(ms, str(out))
        rec["hash_seconds"] = round(time.time() - t1, 1)
        result["stages"][stage] = rec
        io = rec["io"]
        print(
            f"{a.fixture} {stage}: rc {rec['rc']}, {rec['seconds']} s, CPU "
            f"{rec['cpu_seconds']} s, I/O wait "
            f"{io.get('cgroup_io_some_seconds', io.get('d_state_seconds'))} s",
            flush=True,
        )
        note = io_note(stage, rec)
        if note:
            print(note, flush=True)
            rec["note"] = note
        if not rec["sha256"]:
            print(f"warning: {stage} wrote no file in {run_dir / stage}", flush=True)
        (out / "bench.json").write_text(json.dumps(result, indent=1) + "\n")
        if rec["rc"]:
            break
    result["total_seconds"] = round(time.time() - t0, 1)
    if a.expect:
        result["expect"] = a.expect
        old = json.loads(Path(a.expect).read_text())
        result["differences"] = compare(result, old)
        print(f"{len(result['differences'])} differences from {a.expect}")
        for line in compare_times(result, old):
            print(line)
    (out / "bench.json").write_text(json.dumps(result, indent=1) + "\n")
    if not a.keep:
        for path in (ms, ms.with_name(ms.name + ".flagversions")):
            if path.exists():
                writable(path)
                shutil.rmtree(path)
    return 1 if any(r["rc"] for r in result["stages"].values()) else 0


if __name__ == "__main__":
    sys.exit(main())
