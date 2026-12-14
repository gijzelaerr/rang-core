# SPDX-License-Identifier: MIT
"""The output-hash gate: every stage's outputs on A1 small, hashed and
compared with the archived reference of this platform (issue #367,
research/determinism-matrix.md).

    python tools/output_hash_gate.py              # compare; exit 0 only on equality
    python tools/output_hash_gate.py --update     # record this platform's reference
    python tools/output_hash_gate.py --json       # the report as JSON
    python tools/output_hash_gate.py --keep DIR   # run in DIR and keep it

It writes A1 small (research/a1-simtruth.md, from seeds) into a scratch
directory, then runs the stages of `rang-core run` one at a time on the
tutorial's configuration (examples/ms-to-image/config.yaml) with one selfcal
round (Sp) added: generate, flag, calibrate, apply, image, selfcal. A second
case, `selfcal-sd` (issue #459), runs one Sd round with the selfcal defaults,
so `selfcal.solver_flags.mode: auto` runs QuartiCal's mad_flags pass (#436),
on the MS and run directory as image left them (restored to the same path, as
a run directory refuses another MS). A third case, `lightcurve` (issue #515),
runs `rang-core lightcurve` on the MS as image left it (CORRECTED_DATA minus
MODEL_DATA of the target; the command only reads the MS): `LIGHTCURVE_ARGS`,
four positions (one outside the snapshots), four intervals of 14
integrations, a dynamic spectrum in four channel groups and the four dirty
snapshots as FITS. After each stage it hashes canonical content, not file
bytes:

- the Measurement Set columns the stage writes (`MS_COLUMNS`);
- every column of every CASA table in the stage's run directory (the
  table's subtables and keywords are not hashed);
- every zarr array in it (selfcal's `gains.qc`), decoded;
- every FITS file's pixels, and its header without `VOLATILE_CARDS`.

The stage's JSON reports, logs, `state.json` and receipts are not hashed:
they hold wall times, hosts and paths (tools/dev_bench.py hashes them
stabilised on the dev fixtures). The exception is the Sd case's
`summary.json` `solver_flags` record (the pass as run and the configured
mode), so the case fails when the pass does not run. Of the lightcurve case
the gate hashes `lightcurve.csv` and `dynspec.csv` as text, the snapshot FITS
as every FITS file, and `lightcurve.json` without its `seconds` block (wall
times) and its `ms` (the scratch path), as sorted JSON. Arrays are hashed as little-endian bytes
with their dtype and shape, so a byte-identical change keeps every hash.

Thread pools are pinned (`THREADS`, through `RAYON_NUM_THREADS` and the
configuration's `data.threads` and `image.threads`), whatever the heavy-lock
hold, and so are gemclean's and the gridder's SIMD levels (`SIMD`, AVX2);
research/determinism-matrix.md says which outputs depend on them.

References are per platform and C runtime (`<sys.platform>-<machine>-<runtime>`,
e.g. `linux-x86_64-glibc2.39`, `win32-amd64-ucrt10.0.26100`; issue #508,
`runtime_key`) in tests/data/output-hashes/a1-small.json, with provenance
(commit, date, host, CPU, versions): images and solutions are not
byte-identical across platforms (docs/limits.md), nor across glibc versions
(2.39 on nash and CI's ubuntu-24.04 runners, 2.43 on glacier's WSL, differ
from calibrate on; research/determinism-matrix.md section 9). CI's `tests` job
runs this gate on ubuntu-24.04 and windows-2025 (issue #433) with
`--require`, so a runner image that moves to another runtime fails rather
than skips; .github/workflows/output-hashes.yml records the references there.
A platform and runtime without a reference is reported as SKIPPED with exit
0, for contributors on other systems; `--update` records one, or, where its
hashes equal another runtime's entry of the platform, adds the runtime to that
entry's `also`. An intended change of outputs records the new reference with
`--update` in the same commit, so the change shows in the diff. `--add`
records only the cases a platform's reference lacks, after every case it has
matched, and leaves the rest of the entry as it was.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "tests" / "data" / "output-hashes" / "a1-small.json"
CONFIG = ROOT / "examples" / "ms-to-image" / "config.yaml"
STRATEGY = ROOT / "examples" / "ms-to-image" / "strategy.yaml"
MS_NAME = "a1-small.ms"
STAGES = ("generate", "flag", "calibrate", "apply", "image", "selfcal")
# Issue #459: one Sd round on image's outputs, solver_flags at its default.
SD_CASE = "selfcal-sd"
# Issue #515: `rang-core lightcurve` on image's outputs.
LC_CASE = "lightcurve"
CASES = STAGES + (SD_CASE, LC_CASE)
THREADS = 4
GENERATE_WORKERS = 2
# The Measurement Set columns each stage writes (those present are hashed).
MS_COLUMNS = {
    "generate": (
        "DATA",
        "FLAG",
        "FLAG_ROW",
        "WEIGHT",
        "SIGMA",
        "WEIGHT_SPECTRUM",
        "UVW",
        "TIME",
        "ANTENNA1",
        "ANTENNA2",
        "FIELD_ID",
    ),
    "flag": ("FLAG", "FLAG_ROW"),
    "calibrate": ("MODEL_DATA", "FLAG"),
    "apply": ("CORRECTED_DATA", "FLAG", "WEIGHT_SPECTRUM"),
    "image": ("MODEL_DATA",),
    "selfcal": ("CORRECTED_DATA", "CORRECTED_1GC", "MODEL_DATA", "FLAG"),
}
MS_COLUMNS[SD_CASE] = MS_COLUMNS["selfcal"]
# FITS header cards that change from run to run or with the version, not
# with the result: dates, the software and its version, free text.
VOLATILE_CARDS = frozenset(
    (
        "DATE",
        "ORIGIN",
        "SOFTWARE",
        "SWVERSIO",
        "VERSION",
        "HISTORY",
        "COMMENT",
        "CHECKSUM",
        "DATASUM",
    )
)
SELFCAL = {
    "rounds": 1,
    "terms": [{"type": "Sp"}],
}
# No solver_flags key: the default (`auto`) is what the case gates.
SELFCAL_SD = {
    "rounds": 1,
    "terms": [{"type": "Sd"}],
}


# The lightcurve case's arguments after the MS (`--out` is added): residual
# light curves of the target at its phase centre, two positions inside the
# 256 x 256 snapshots and one outside them (no pixel), 4 intervals of 14 of
# the 56 integrations, 4 groups of 16 channels, snapshots as FITS. At 3
# arcsec some samples lie beyond the grid's edge, so `outside_grid` counts.
LIGHTCURVE_ARGS = (
    "--field",
    "SIM-TARGET",
    "--position",
    "centre=300.0,-36.0",
    "--position",
    "east=300.05,-36.0",
    "--position",
    "south=300.0,-36.04",
    "--position",
    "far=300.0,-35.6",
    "--interval-steps",
    "14",
    "--size",
    "256",
    "--scale",
    "3asec",
    "--channels-out",
    "4",
    "--fits",
)
# `lightcurve.json` keys left out of the hash: wall times, the scratch path,
# and the model's provenance (issue #213), which names the scratch run state.
LIGHTCURVE_JSON_VOLATILE = ("seconds", "ms", "model_provenance")


def platform_key() -> str:
    return f"{sys.platform}-{platform.machine().lower()}"


def runtime_key() -> str:
    """The C runtime whose libm the outputs depend on (issue #508): `glibc`
    and its version on Linux (2.39 and 2.43 differ from calibrate on,
    research/determinism-matrix.md section 9), `ucrt` and ucrtbase.dll's
    major.minor.build on Windows, `macos` and the major version on macOS;
    empty where unknown."""
    if sys.platform.startswith("linux"):
        lib, version = platform.libc_ver()
        return f"{lib}{version}" if lib and version else ""
    if sys.platform == "win32":
        version = _ucrt_version()
        return f"ucrt{version}" if version else ""
    if sys.platform == "darwin":
        version = platform.mac_ver()[0]
        return f"macos{version.split('.')[0]}" if version else ""
    return ""


def _ucrt_version() -> str:
    """ucrtbase.dll's file version as major.minor.build (Windows only)."""
    try:
        import ctypes
        from ctypes import wintypes

        path = os.path.join(
            os.environ.get("SystemRoot", r"C:\Windows"), "System32", "ucrtbase.dll"
        )
        ver = ctypes.WinDLL("version")
        ver.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, wintypes.LPDWORD]
        ver.GetFileVersionInfoSizeW.restype = wintypes.DWORD
        ver.GetFileVersionInfoW.argtypes = [
            wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
        ]  # fmt: skip
        ver.GetFileVersionInfoW.restype = wintypes.BOOL
        ver.VerQueryValueW.argtypes = [
            ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(wintypes.UINT),
        ]  # fmt: skip
        ver.VerQueryValueW.restype = wintypes.BOOL
        size = ver.GetFileVersionInfoSizeW(path, None)
        if not size:
            return ""
        buf = ctypes.create_string_buffer(size)
        if not ver.GetFileVersionInfoW(path, 0, size, buf):
            return ""
        info, n = ctypes.c_void_p(), wintypes.UINT()
        if not ver.VerQueryValueW(buf, "\\", ctypes.byref(info), ctypes.byref(n)):
            return ""
        # VS_FIXEDFILEINFO: signature, struct version, file version MS, LS
        fixed = ctypes.cast(info, ctypes.POINTER(ctypes.c_uint32 * 4)).contents
        ms, ls = fixed[2], fixed[3]
        return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}"
    except (OSError, AttributeError, ValueError):
        return ""


def reference_key(key: str | None = None, runtime: str | None = None) -> str:
    """The reference's key: `<platform>-<runtime>`, e.g.
    `linux-x86_64-glibc2.39` (the platform alone where the runtime is
    unknown)."""
    key = platform_key() if key is None else key
    runtime = runtime_key() if runtime is None else runtime
    return f"{key}-{runtime}" if runtime else key


def find_entry(reference: dict, key: str, runtime: str):
    """`(name, entry)` of the reference that holds for this platform and
    runtime: the entry recorded on it, or one whose `also` lists the runtime
    (recorded by `--update` on a host that reproduced it); `(None, None)`."""
    platforms = reference["platforms"]
    name = reference_key(key, runtime)
    if name in platforms:
        return name, platforms[name]
    for other, entry in platforms.items():
        if (
            entry.get("platform") == key
            and runtime
            and runtime in entry.get("also", ())
        ):
            return other, entry
    return None, None


def runtimes_of(reference: dict, key: str) -> list[str]:
    """Every runtime with a reference for platform `key`."""
    out = []
    for entry in reference["platforms"].values():
        if entry.get("platform") == key:
            out += [entry.get("runtime", "")] + list(entry.get("also", ()))
    return out


# --- canonical content -------------------------------------------------------


def array_digest(array) -> str:
    """SHA-256 of an array's dtype, shape and little-endian bytes (strings
    joined by NUL)."""
    a = np.asarray(array)
    h = sha256()
    if a.dtype == object or a.dtype.kind in "US":
        h.update(f"str{a.shape}".encode())
        h.update("\x00".join(str(v) for v in a.ravel()).encode("utf-8"))
        return h.hexdigest()
    a = np.ascontiguousarray(a, dtype=a.dtype.newbyteorder("<"))
    h.update(f"{a.dtype.str}{a.shape}".encode())
    h.update(a.tobytes())
    return h.hexdigest()


def text_digest(text: str) -> str:
    return sha256(text.encode("utf-8")).hexdigest()


def fits_header_text(header) -> str:
    """The header's cards without `VOLATILE_CARDS`, one `KEY=value` a line."""
    lines = []
    for card in header.cards:
        key = card.keyword
        if not key or key in VOLATILE_CARDS:
            continue
        lines.append(f"{key}={card.value!r}")
    return "\n".join(lines)


def ms_arrays(ms: Path, stage: str):
    """(name, array) of the stage's Measurement Set columns."""
    from rang import core_ms

    with core_ms.open_table(str(ms)) as t:
        names = set(t.colnames())
        for col in MS_COLUMNS[stage]:
            if col in names:
                yield f"ms:{col}", t.getcol(col)


def _tables(base: Path):
    """CASA tables under `base`, not descending into a table (subtables)."""
    if (base / "table.dat").is_file():
        yield base
        return
    for p in sorted(base.iterdir()):
        if p.is_dir():
            yield from _tables(p)


def zarr_array(array_dir: Path):
    """A blosc zarr v2 array (selfcal's gains.qc) decoded whole by the core's
    blosc decoder (rang.core_zarr); missing chunks take the fill value."""
    from rang import core_zarr

    meta = core_zarr.array_meta(array_dir)
    dtype, shape, chunks = np.dtype(meta["dtype"]), meta["shape"], meta["chunks"]
    fill = meta.get("fill_value")
    out = np.full(shape, 0 if fill is None else fill, dtype=dtype)
    sep = meta.get("dimension_separator", ".")
    for path in sorted(array_dir.iterdir()):
        if path.name.startswith("."):
            continue
        index = [int(i) for i in path.name.split(sep)] if shape else []
        block = np.frombuffer(core_zarr.read_chunk(path), dtype=dtype)
        block = block.reshape(chunks) if shape else block.reshape(())
        where = tuple(
            slice(i * c, min((i + 1) * c, n)) for i, c, n in zip(index, chunks, shape)
        )
        out[where] = block[tuple(slice(0, s.stop - s.start) for s in where)]
    return out


def run_dir_items(stage_dir: Path):
    """(name, array-or-text) of the CASA tables, zarr arrays and FITS files under
    `stage_dir` (a stage's directory in the run directory)."""
    from astropy.io import fits
    from rang import core_ms

    if not stage_dir.is_dir():
        return
    rel = stage_dir.parent
    for table in _tables(stage_dir):
        name = table.relative_to(rel).as_posix()
        with core_ms.open_table(str(table)) as t:
            for col in sorted(t.colnames()):
                try:
                    value = t.getcol(col)
                except OSError as exc:  # e.g. a WEIGHT column with no arrays
                    value = f"unreadable: {exc}"
                yield f"table:{name}:{col}", value
    for array_dir in sorted(p.parent for p in stage_dir.rglob(".zarray")):
        yield f"zarr:{array_dir.relative_to(rel).as_posix()}", zarr_array(array_dir)
    for path in sorted(stage_dir.rglob("*.fits")):
        name = path.relative_to(rel).as_posix()
        with fits.open(path, memmap=False) as hdus:
            for i, hdu in enumerate(hdus):
                tag = f"fits:{name}" + (f"[{i}]" if i else "")
                if hdu.data is not None:
                    yield tag, np.asarray(hdu.data)
                yield tag + "#header", fits_header_text(hdu.header)


def stage_items(stage: str, ms: Path, run_dir: Path):
    """(name, array-or-text) of everything the gate hashes after `stage`
    (a stage, or the Sd case, whose outputs are selfcal's)."""
    if stage == LC_CASE:  # reads the MS only; its outputs are beside it
        yield from lightcurve_items(ms.with_name(LC_CASE))
        return
    yield from ms_arrays(ms, stage)
    if stage == SD_CASE:
        yield from run_dir_items(run_dir / "selfcal")
        yield "summary:solver_flags", solver_flags_record(run_dir / "selfcal")
    elif stage != "generate":
        yield from run_dir_items(run_dir / stage)


def solver_flags_record(stage_dir: Path) -> str:
    """selfcal's `summary.json` `solver_flags` record as sorted JSON, or
    `absent` (issue #459: the Sd case fails when the pass did not run)."""
    summary = json.loads((stage_dir / "summary.json").read_text(encoding="utf-8"))
    record = summary.get("solver_flags")
    return "absent" if record is None else json.dumps(record, sort_keys=True)


def lightcurve_items(out: Path):
    """(name, array-or-text) of `rang-core lightcurve`'s directory `out`
    (issue #515): the two CSVs as text, `lightcurve.json` without
    `LIGHTCURVE_JSON_VOLATILE` as sorted JSON, the snapshot FITS. A file that
    is not there is `absent`, so it shows as a difference."""
    for name in ("lightcurve.csv", "dynspec.csv"):
        path = out / name
        yield (
            f"csv:{out.name}/{name}",
            path.read_bytes().decode("utf-8") if path.is_file() else "absent",
        )
    path = out / "lightcurve.json"
    if path.is_file():
        record = json.loads(path.read_text(encoding="utf-8"))
        for key in LIGHTCURVE_JSON_VOLATILE:
            record.pop(key, None)
        yield f"json:{out.name}/{path.name}", json.dumps(record, sort_keys=True)
    else:
        yield f"json:{out.name}/{path.name}", "absent"
    yield from run_dir_items(out)


def digest(value) -> str:
    return text_digest(value) if isinstance(value, str) else array_digest(value)


# --- the chain ---------------------------------------------------------------


def write_config(
    work: Path,
    threads: int = THREADS,
    processes: int = 1,
    chunk_rows=None,
    selfcal=None,
    name: str = "config.yaml",
) -> Path:
    """The tutorial configuration with one selfcal round (`selfcal`, default
    `SELFCAL`), pinned threads (`chunk_rows`: data.chunk_rows, for the
    determinism matrix), written to `work / name`."""
    import yaml

    config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    config["image"]["threads"] = threads
    config.setdefault("data", {})
    config["data"]["threads"] = threads
    config["data"]["processes"] = processes
    if chunk_rows:
        config["data"]["chunk_rows"] = chunk_rows
    config["selfcal"] = dict(SELFCAL if selfcal is None else selfcal)
    config["run"]["stages"] = list(STAGES[1:])
    shutil.copy(STRATEGY, work / STRATEGY.name)
    path = work / name
    path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    return path


# SIMD levels pinned so that one reference can serve every x86-64-v3 host of
# a platform (GitHub's runners, four CPU models with and without AVX-512,
# reproduce nash's and glacier's references: research/determinism-matrix.md
# section 9): gemclean's AVX-512 gather sum agrees with AVX2 to rounding only
# (RANG_GEMCLEAN_SIMD in rang.core.ENVIRONMENT); the gridder's levels agree
# bit for bit, pinned all the same.
SIMD = {"RANG_GEMCLEAN_SIMD": "avx2", "RANG_WGRIDDER_SIMD": "avx2"}


def stage_env(threads: int) -> dict:
    env = dict(os.environ)
    env.update(SIMD)
    for var in (
        "RAYON_NUM_THREADS",
        "OMP_NUM_THREADS",
        "MKL_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
    ):
        env[var] = str(threads)
    return env


def generate(work: Path, workers: int = GENERATE_WORKERS, log=None) -> Path:
    cmd = [sys.executable, "-m", "rang.simtruth_ms", "generate", "small", str(work)]
    cmd += ["--workers", str(workers)]
    _call(cmd, work / "generate.log", dict(os.environ))
    return work / MS_NAME


def run_stage(stage: str, config: Path, ms: Path, threads: int, log=None) -> None:
    cmd = [sys.executable, "-m", "rang.core_cli", stage, str(config), str(ms)]
    _call(cmd, log or ms.parent / f"{stage}.log", stage_env(threads))


def run_lightcurve(ms: Path, threads: int, log=None) -> Path:
    """`rang-core lightcurve` with `LIGHTCURVE_ARGS` on `ms`, into the new
    directory `lightcurve` beside it; no receipt (it holds times and paths)."""
    out = ms.with_name(LC_CASE)
    cmd = [sys.executable, "-m", "rang.core_cli", "--no-receipt", "lightcurve"]
    cmd += [str(ms), *LIGHTCURVE_ARGS, "--out", str(out)]
    _call(cmd, log or ms.parent / f"{LC_CASE}.log", stage_env(threads))
    return out


def _call(cmd, log: Path, env) -> None:
    with open(log, "w", encoding="utf-8") as out:
        rc = subprocess.call(
            [str(c) for c in cmd], stdout=out, stderr=subprocess.STDOUT, env=env
        )
    if rc:
        tail = log.read_text(encoding="utf-8", errors="replace")[-3000:]
        raise RuntimeError(f"{' '.join(map(str, cmd))} exited {rc}:\n{tail}")


def run_chain(work: Path, threads: int = THREADS, processes: int = 1, ms=None):
    """Run every stage in `work`; yield (stage, seconds, items) after each.
    `ms`: an A1 small MS to copy instead of generating one."""
    work.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    if ms is None:
        ms = generate(work)
    else:
        shutil.copytree(ms, work / MS_NAME)
        ms = work / MS_NAME
    run_dir = ms.with_name(ms.name + ".rang-run")
    yield (
        "generate",
        time.perf_counter() - started,
        stage_items("generate", ms, run_dir),
    )
    config = write_config(work, threads, processes)
    snap = work / "after-image"
    lightcurve_seconds = 0.0
    for stage in STAGES[1:]:
        started = time.perf_counter()
        run_stage(stage, config, ms, threads)
        seconds = time.perf_counter() - started
        if stage == "image":  # the Sd and lightcurve cases start from here
            shutil.copytree(ms, snap / ms.name)
            shutil.copytree(run_dir, snap / run_dir.name)
            # Issue #515: the light curves of image's outputs, run here (the
            # command only reads the MS) and reported last, as CASES has it.
            started = time.perf_counter()
            run_lightcurve(ms, threads)
            lightcurve_seconds = time.perf_counter() - started
        yield stage, seconds, stage_items(stage, ms, run_dir)
    # Issue #459: one Sd round on image's outputs at the same path (its
    # seconds include the restore, not the copy after image).
    started = time.perf_counter()
    for path in (ms, run_dir):
        shutil.rmtree(path)
        shutil.move(str(snap / path.name), str(path))
    sd_config = write_config(
        work, threads, processes, selfcal=SELFCAL_SD, name="config-sd.yaml"
    )
    run_stage("selfcal", sd_config, ms, threads, log=work / f"{SD_CASE}.log")
    seconds = time.perf_counter() - started
    yield SD_CASE, seconds, stage_items(SD_CASE, ms, run_dir)
    yield LC_CASE, lightcurve_seconds, stage_items(LC_CASE, ms, run_dir)


def hashes(work: Path, threads: int = THREADS, processes: int = 1):
    """({stage: {item: sha256}}, {stage: seconds})."""
    got, seconds = {}, {}
    for stage, wall, items in run_chain(work, threads, processes):
        got[stage] = {name: digest(value) for name, value in items}
        seconds[stage] = round(wall, 2)
    return got, seconds


# --- reference ---------------------------------------------------------------


def cpu_model() -> str:
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or platform.machine()


def provenance(seconds: dict) -> dict:
    import astropy

    def git(*args):
        try:
            return subprocess.run(
                ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
            ).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            return ""

    return {
        "commit": git("rev-parse", "HEAD"),
        "dirty": bool(git("status", "--porcelain", "--untracked-files=no")),
        "recorded_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "host": platform.node(),
        "cpu": cpu_model(),
        "rustc": _rustc(),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "astropy": astropy.__version__,
        "threads": THREADS,
        "simd": SIMD,
        "generate_workers": GENERATE_WORKERS,
        "selfcal": SELFCAL,
        "selfcal_sd": SELFCAL_SD,
        "lightcurve": list(LIGHTCURVE_ARGS),
        "seconds": seconds,
        "command": "python tools/output_hash_gate.py --update",
        "runtime": runtime_key(),
    }


def _rustc() -> str:
    """The toolchain the checks build with (rang.check's TOOLCHAIN)."""
    try:
        from rang.check import TOOLCHAIN

        return subprocess.run(
            ["rustc", f"+{TOOLCHAIN}", "--version"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (ImportError, OSError, subprocess.CalledProcessError):
        return ""


def load_reference() -> dict:
    if REFERENCE.is_file():
        return json.loads(REFERENCE.read_text(encoding="utf-8"))
    return {"schema": "rang-output-hashes", "version": 1, "platforms": {}}


def compare(got: dict, want: dict) -> list[str]:
    """Items whose hash differs, or that one side lacks, as `stage item`."""
    out = []
    for stage in CASES:
        g, w = got.get(stage, {}), want.get(stage, {})
        for name in sorted(set(g) | set(w)):
            if g.get(name) != w.get(name):
                why = (
                    "missing"
                    if name not in g
                    else "new"
                    if name not in w
                    else "differs"
                )
                out.append(f"{stage} {name} ({why})")
    return out


def add_cases(reference: dict, key: str, got: dict, seconds: dict, total) -> int:
    """`--add`: record the cases this platform and runtime's reference
    (`find_entry`) lacks, with their own provenance under
    `provenance["added"]`, when every case it has matches (the recorded
    hashes and provenance are left as they were)."""
    name, entry = find_entry(reference, key, runtime_key())
    if entry is None:
        raise SystemExit(
            f"output-hash gate: no reference for {reference_key(key)}; use --update"
        )
    key = name
    have = entry["hashes"]
    diffs = compare({s: got.get(s, {}) for s in have}, have)
    if diffs:
        print("\n".join(f"  {d}" for d in diffs))
        raise SystemExit(
            f"output-hash gate: {key} differs from its reference; not added"
        )
    new = [s for s in CASES if s not in have]
    if not new:
        print(f"output-hash gate: {key} has every case; nothing added")
        return 0
    added = provenance({s: seconds[s] for s in new})
    for name in ("threads", "simd", "generate_workers", "selfcal"):
        added.pop(name)
    for case, name in ((SD_CASE, "selfcal_sd"), (LC_CASE, "lightcurve")):
        if case not in new:  # each added case keeps its own settings only
            added.pop(name)
    added.pop("runtime", None)
    added["command"] = "python tools/output_hash_gate.py --add"
    added["total_seconds"] = total
    for stage in new:
        entry["hashes"][stage] = got[stage]
        entry["provenance"].setdefault("added", {})[stage] = added
    _write(reference)
    n = sum(len(got[s]) for s in new)
    print(f"output-hash gate: added {n} hashes of {', '.join(new)} for {key}")
    return 0


def update(reference: dict, key: str, runtime: str, got, seconds, total) -> str:
    """`--update`: record this platform and runtime's reference under
    `reference_key`. Where another runtime's reference of the platform has
    the same hashes, this runtime is added to its `also` instead (one entry
    for the runtimes that agree, e.g. two Windows builds). Re-recording an
    entry drops its `also`: the other runtimes have not been checked against
    the new hashes."""
    platforms = reference["platforms"]
    name = reference_key(key, runtime)
    for other, entry in platforms.items():
        if (
            other != name
            and entry.get("platform") == key
            and runtime
            and entry["hashes"] == got
        ):
            if runtime not in entry.setdefault("also", []):
                entry["also"].append(runtime)
            platforms.pop(name, None)
            _write(reference)
            return f"output-hash gate: {other} holds for {runtime} too; recorded in its also"
    platforms[name] = {
        "platform": key,
        "runtime": runtime,
        "provenance": provenance(seconds),
        "hashes": got,
    }
    _write(reference)
    n = sum(len(v) for v in got.values())
    return f"output-hash gate: recorded {n} hashes for {name} ({total} s)"


def _write(reference: dict) -> None:
    REFERENCE.parent.mkdir(parents=True, exist_ok=True)
    REFERENCE.write_text(
        json.dumps(reference, indent=1, sort_keys=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--update", action="store_true", help="record this platform")
    p.add_argument(
        "--add",
        action="store_true",
        help="record only the cases this platform's reference lacks, "
        "after every case it has matched",
    )
    p.add_argument("--json", action="store_true", help="print the report as JSON")
    p.add_argument("--keep", help="run in this directory and keep it")
    p.add_argument(
        "--require",
        action="store_true",
        help="fail (exit 1) when this platform and runtime has no reference "
        "(CI: a runner image that moved to another glibc fails, not skips)",
    )
    a = p.parse_args(argv)
    key, runtime = platform_key(), runtime_key()
    started = time.perf_counter()
    if a.keep:
        work = Path(a.keep).resolve()
        if work.exists():
            raise SystemExit(f"output-hash gate: {work} exists")
        got, seconds = hashes(work)
    else:
        with tempfile.TemporaryDirectory(prefix="rang-output-hashes-") as tmp:
            got, seconds = hashes(Path(tmp) / "run")
    total = round(time.perf_counter() - started, 1)
    reference = load_reference()
    if a.add:
        return add_cases(reference, key, got, seconds, total)
    if a.update:
        print(update(reference, key, runtime, got, seconds, total))
        return 0
    name, entry = find_entry(reference, key, runtime)
    if entry is None:
        held = runtimes_of(reference, key)
        why = (
            f"the {key} references hold for {', '.join(r or '?' for r in held)}, "
            f"this host has {runtime or 'an unknown runtime'}"
            if held
            else f"no reference for {key}"
        )
        print(
            f"output-hash gate: {'FAIL' if a.require else 'SKIPPED'}, {why} in "
            f"{REFERENCE.relative_to(ROOT).as_posix()} ({total} s); "
            "record one with --update"
        )
        return 1 if a.require else 0
    diffs = compare(got, entry["hashes"])
    report = {
        "platform": name,
        "reference": entry["provenance"],
        "seconds": seconds,
        "total_seconds": total,
        "differences": diffs,
        "pass": not diffs,
    }
    if a.json:
        print(json.dumps(report, indent=1))
    else:
        for stage in CASES:
            bad = [d for d in diffs if d.split(" ", 1)[0] == stage]
            n = len(got.get(stage, {}))
            print(
                f"  {'ok  ' if not bad else 'FAIL'} {stage}: {n} items, "
                f"{seconds.get(stage, 0):.1f} s"
            )
            for d in bad:
                print(f"       {d}")
        ref = entry["provenance"]
        print(
            f"output-hash gate: {'PASS' if not diffs else 'FAIL'} ({total} s, "
            f"{name}, reference {ref.get('commit', '')[:8]} on {ref.get('host')})"
        )
        if diffs:
            print(
                "  an intended change records the new reference with "
                "`python tools/output_hash_gate.py --update` in the same commit"
            )
    return 0 if not diffs else 1


if __name__ == "__main__":
    sys.exit(main())
