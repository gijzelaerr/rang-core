# SPDX-License-Identifier: MIT
"""The scheduled GPU parity run on the GPU host (issue #405; #368).

    python tools/gpu_parity.py [--no-build] [--owner rang] [--out DIR]

Run it from a checkout kept for this job (a dedicated worktree, for example
`~/Worktrees/rang/gpu-parity-weekly` detached at `origin/main`): the build
step installs the extension with the cargo feature `gpu` into that
checkout's `.venv` and `python/rang/`, which a later default build there
replaces. Three steps:

1. **build**, CPU only, under the main checkout's heavy lock (`run --slots
   4 --mem 8`): `maturin develop --release --features gpu` (skipped by
   `--no-build`) and `cargo test --no-run --features gpu` in the target
   directory of `rang-core check`'s gpu steps (always, so nothing compiles
   inside the booking).
2. inside a 4-slot heavy-lock hold, **book** the GPU through
   `~/.gpu/gpu_run.py run --owner <owner>` and, inside the booking, rerun
   this script with
   `--inner`, which runs with `RANG_REQUIRE_GPU=1` (a missing adapter fails,
   never skips):
   - the Rust GPU tests (`cargo test --features gpu -- gpu::`), whose
     `GPU parity ran: ...` lines name the adapter;
   - `tests/test_x2_gpu.py`;
   - the public fixture's f64 image on the GPU against the CPU, max |GPU -
     CPU| / peak <= 1e-10 for the dirty image and the PSF (criterion 4 of
     research/x2-wgpu.md), and the f32 image reported against task A's
     8.8e-6 (as notebook 09 does).
3. **record**: `<out>/<UTC time>.json` (pass, each part's status, a
   failing part's test names and output tail, adapter and driver, the
   fixture figures, wall times, the commit) and one line in
   `<out>/history.jsonl`; the last line printed is `gpu_parity: PASS` or
   `gpu_parity: FAIL`, and the exit status is 0 only for PASS. A tool-timings
   row is printed for the coordinator to copy.

`<out>` defaults to the checkout's `outputs/gpu-parity`. How to schedule it
weekly is in docs/agents/gpu-parity.md; tools/gpu_parity_weekly.py is the
scheduled wrapper.
"""

import argparse
import json
import os
import platform
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GPU_RUN = Path.home() / ".gpu" / "gpu_run.py"
HEAVY_LOCK = Path.home() / "Github" / "rang" / "tools" / "heavy_lock.py"
TOOLCHAIN = "1.100.1"
GPU_TARGET = str(Path("core") / "target" / "feature-gpu")
F64_BOUND = 1e-10  # research/x2-wgpu.md criterion 4 (frozen)
F32_REPORT = 8.8e-6  # task A's dirty-pixel tolerance, reported only
TAIL = 40  # output lines a failing part keeps in the record


def venv_python(root):
    scripts = "Scripts" if os.name == "nt" else "bin"
    exe = "python.exe" if os.name == "nt" else "python"
    path = root / ".venv" / scripts / exe
    return str(path) if path.exists() else sys.executable


def run(argv, env=None, cwd=None):
    """(status, combined output, seconds)."""
    start = time.perf_counter()
    proc = subprocess.run(
        argv,
        cwd=cwd or ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return proc.returncode, proc.stdout, time.perf_counter() - start


def build(py, env, extension=True):
    """The extension with the feature `gpu` (when `extension`) and the GPU
    tests' binaries, under the heavy lock and before the GPU is booked, so
    the booking never waits on a compile."""
    lock = [sys.executable, str(HEAVY_LOCK), "run", "--slots", "4", "--mem", "8", "--"]
    maturin = [py, "-m", "maturin", "develop", "--release", "--features", "gpu"]
    if run([py, "-c", "import pip"], env)[0]:
        maturin.append("--uv")  # a venv made by `uv venv` has no pip
    steps = [
        (
            [*lock, "cargo", f"+{TOOLCHAIN}", "test", "--release", "--no-run", "-q",
             "--manifest-path", "core/Cargo.toml", "--features", "gpu"],
            {**env, "CARGO_TARGET_DIR": GPU_TARGET},
        ),
    ]  # fmt: skip
    if extension:
        steps.insert(0, ([*lock, *maturin], {**env, "RUSTUP_TOOLCHAIN": TOOLCHAIN}))
    total = 0.0
    for argv, step_env in steps:
        status, text, seconds = run(argv, step_env)
        total += seconds
        if status:
            sys.stdout.write(text[-4000:])
            return False, total
    return True, total


def fixture_parity():
    """The public fixture's image on the CPU and on the GPU (f64, f32)."""
    os.environ.setdefault("RAYON_NUM_THREADS", "4")
    import numpy as np
    from rang.notebook import data, gains, image

    ds = data.load_fixture(cache_dir=data.default_cache_dir())
    sol = gains.solve(ds)
    start = time.perf_counter()
    cpu = image.image(ds, sol, device="cpu")
    out = {"cpu_s": time.perf_counter() - start}
    for precision in ("f64", "f32"):
        start = time.perf_counter()
        gpu = image.image(ds, sol, device="gpu", precision=precision)
        out[f"{precision}_s"] = time.perf_counter() - start
        for kind in ("dirty", "psf"):
            peak = float(np.abs(cpu[kind]).max())
            out[f"{precision}_{kind}"] = (
                float(np.abs(gpu[kind] - cpu[kind]).max()) / peak
            )
        norm = "psf_normalization"
        out[f"{precision}_psf_normalization"] = abs(
            gpu["stats"][norm] / cpu["stats"][norm] - 1
        )
        out[f"{precision}_counters_equal"] = {
            k: v for k, v in gpu["stats"].items() if k != norm
        } == {k: v for k, v in cpu["stats"].items() if k != norm}
    out["f64_pass"] = (
        max(out["f64_dirty"], out["f64_psf"]) <= F64_BOUND and out["f64_counters_equal"]
    )
    out["f64_bound"] = F64_BOUND
    out["f32_within_task_a"] = out["f32_dirty"] <= F32_REPORT
    return out


def inner(out_json):
    """The booked part: every check with RANG_REQUIRE_GPU=1."""
    sys.path.insert(0, str(ROOT / "python"))
    from rang import check, core_grid

    os.environ["RANG_REQUIRE_GPU"] = "1"
    env = dict(os.environ)
    record = {"parts": {}}
    available, adapter = core_grid.gpu_available()
    record["adapter"] = adapter
    record["gpu_compiled"] = core_grid.gpu_compiled()
    status, text, seconds = run(
        ["cargo", f"+{TOOLCHAIN}", "test", "--release", "-q",
         "--manifest-path", "core/Cargo.toml", "--features", "gpu", "--", "gpu::"],
        {**env, "CARGO_TARGET_DIR": GPU_TARGET},
    )  # fmt: skip
    summary = re.findall(r"^test result: .*$", text, re.MULTILINE)
    record["parts"]["rust_gpu_tests"] = {
        "status": status,
        "verdict": check.gpu_parity(text, status),
        "summary": summary[:1],
        "seconds": seconds,
        "failed": re.findall(r"^---- (\S+) stdout ----$", text, re.MULTILINE),
        "tail": text.strip().splitlines()[-TAIL:] if status else [],
    }
    status, text, seconds = run(
        [sys.executable, "-m", "pytest", "-q", "-rfExs", "tests/test_x2_gpu.py"], env
    )
    record["parts"]["pytest_x2_gpu"] = {
        "status": status,
        "summary": text.strip().splitlines()[-1:] if text.strip() else [],
        "seconds": seconds,
        "failed": re.findall(r"^(?:FAILED|ERROR) (\S+)", text, re.MULTILINE),
        "tail": text.strip().splitlines()[-TAIL:] if status else [],
    }
    if available:
        try:
            parity = fixture_parity()
            record["parts"]["fixture_f64"] = {
                "status": 0 if parity["f64_pass"] else 1,
                **parity,
            }
        except Exception as error:  # noqa: BLE001 - recorded, fails the run
            record["parts"]["fixture_f64"] = {"status": 1, "error": repr(error)}
    else:
        record["parts"]["fixture_f64"] = {"status": 1, "error": f"not run: {adapter}"}
    rust = record["parts"]["rust_gpu_tests"]["verdict"]
    record["pass"] = (
        available
        and rust.startswith("ran (")
        and all(p["status"] == 0 for p in record["parts"].values())
    )
    Path(out_json).write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    return 0 if record["pass"] else 1


def git(*args):
    status, text, _ = run(["git", *args])
    return text.strip() if status == 0 else None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--no-build", action="store_true", help="skip the build step")
    parser.add_argument("--owner", default="rang", help="gpu_run.py booking owner")
    parser.add_argument("--vram", default="4", help="GB booked (default 4)")
    parser.add_argument("--hours", default="1", help="booking length (default 1)")
    parser.add_argument("--out", help="result directory (outputs/gpu-parity)")
    parser.add_argument(
        "--fixture",
        help="outer_scans.zip of the public fixture (sets RANG_FIXTURE; by "
        "default RANG_FIXTURE or the notebook cache)",
    )
    parser.add_argument("--inner", metavar="JSON", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.inner:
        return inner(args.inner)

    out = Path(args.out) if args.out else ROOT / "outputs" / "gpu-parity"
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    py = venv_python(ROOT)
    env = dict(os.environ)
    env["PATH"] = os.pathsep.join([str(Path.home() / ".cargo" / "bin"), env["PATH"]])
    env.setdefault("CARGO_BUILD_JOBS", "4")  # the heavy-lock hold's slots
    if args.fixture:
        env["RANG_FIXTURE"] = str(Path(args.fixture).resolve())
    started = time.perf_counter()
    record = {
        "time_utc": stamp,
        "host": platform.node(),
        "commit": git("rev-parse", "HEAD"),
        "dirty_tree": bool(git("status", "--porcelain", "--untracked-files=no")),
        "extension_built": not args.no_build,
    }
    ok = True
    ok, record["build_s"] = build(py, env, extension=not args.no_build)
    inner_json = out / f"{stamp}.inner.json"
    if ok:
        # The CPU hold first, the GPU booking inside it: the booking starts
        # only when the slots are free, so the GPU is never held idle.
        booked = [
            sys.executable, str(HEAVY_LOCK), "run", "--slots", "4", "--mem", "8", "--",
            sys.executable, str(GPU_RUN), "run", "--owner", args.owner,
            "--vram", args.vram, "--hours", args.hours, "--",
            py, str(Path(__file__).resolve()), "--inner", str(inner_json),
        ]  # fmt: skip
        status, text, record["booked_s"] = run(booked, env)
        record["booked_status"] = status
        record["booked_log_tail"] = text.strip().splitlines()[-20:]
    else:
        record["error"] = "build failed"
    if inner_json.exists():
        record.update(json.loads(inner_json.read_text(encoding="utf-8")))
        inner_json.unlink()
    record["pass"] = bool(
        ok and record.get("pass") and record.get("booked_status") == 0
    )
    record["wall_s"] = time.perf_counter() - started
    path = out / f"{stamp}.json"
    path.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    with open(out / "history.jsonl", "a", encoding="utf-8") as history:
        line = {k: record.get(k) for k in ("time_utc", "commit", "pass", "adapter")}
        history.write(json.dumps({**line, "file": path.name}) + "\n")
    fixture = record.get("parts", {}).get("fixture_f64", {})
    figures = (
        f"f64 dirty {fixture['f64_dirty']:.1e}, PSF {fixture['f64_psf']:.1e} of peak"
        if "f64_dirty" in fixture
        else "fixture not compared"
    )
    print(f"record: {path}")
    print(
        f"tool-timings row: | {stamp[:4]}-{stamp[4:6]}-{stamp[6:8]} | gpu_parity.py "
        f"(host {record['host']}, booked GPU, 4 slots) | public fixture + GPU tests "
        f"| {record['wall_s']:.0f} s | – | {'pass' if record['pass'] else 'FAIL'}; "
        f"{figures} |"
    )
    print(f"gpu_parity: {'PASS' if record['pass'] else 'FAIL'}")
    return 0 if record["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
