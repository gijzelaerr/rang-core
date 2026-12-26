# SPDX-License-Identifier: MIT
"""`snel`: the command line (research/w2-commands.md, research/p9-cli.md;
before task P9, research/core-h-recipes.md).

    snelkat [--receipt PATH | --no-receipt] [--no-pin-threads] COMMAND ...
    snel flag | calibrate | apply | image | selfcal | run CONFIG MS
    snel config defaults | check CONFIG [MS]
    snel research STAGE VERB ARGS...   # the research chains
    snel research STAGE -h             # the verbs of a stage
    snel check [--rust | --python | --all]

Task W2 added the commands for a user's own Measurement Set
(`snel.core_config`, `snel.core_pipeline`) and moved the research stages
under `snel research`; the stage functions below keep their names and
signatures. Each of the new commands writes a receipt into
`<run>/receipts/` unless `--receipt PATH` or `--no-receipt` is given.

Research stages and verbs (`STAGES`): every stage has `compare` (its comparator) and
most have `run` and `archive`. `compare` of injections, actions, prospective,
signal, trend, imaging, flags, weights, gridder and backends runs the
comparator engine `snel.core_compare` in this process with the arguments
of the frozen `examples/compare_core_<stage>.py`, and prints, writes and
exits exactly as that script does. Verbs of kind "script" run the named
driver in `examples/` unchanged (a checkout is needed); the others call the
package. `snel STAGE archive RUN OUT.json` writes a `snel.archive`
(version 1) that every comparator accepts as an oracle.

Every invocation writes a `snel.receipt` (version 3): command, commit (null
outside a source checkout), source (checkout, distribution version and
extension SHA256), environment (interpreter, platform, the extension, every
thread setting and every recorded `SNEL_*` variable of `core.ENVIRONMENT`),
inputs and outputs with hashes, timings, exit status and, for `compare`, the
verdict (`check` writes one only with `--receipt PATH`). By default it is
written beside the primary output as `<output>.<verb>.snel-receipt.json`:
beside a stage's run directory for `run` (so the side-effect audit's
`only_result_written` is unaffected), beside the comparator's receipt for
`compare`, which may be inside a run directory; the backends comparator
skips these files when it compares two suites.

Before NumPy, SciPy or JAX is imported, the CLI caps the BLAS and XLA thread
pools as `tests/conftest.py` does (an explicit environment setting wins;
`--no-pin-threads` or `SNEL_PIN_THREADS=0` turns the caps off; a value
`tools/heavy_lock.py run` exported, listed in `RANG_HEAVY_THREADS_SET`, is a
ceiling and still capped). The Rust core's `RAYON_NUM_THREADS` is left alone
and recorded: under the heavy lock it is the hold's slots, and every rayon
pool sized by default (solves, applies, predicts, GeMClean without `-j`)
follows it; unset, rayon uses every core.

The legacy forms still work under `research`: `snel research injections
RUN PREPARED ...` (the verb `run` is implied), `snel research
trend-mirror MIRROR SOURCE` and `snel research compare STAGE RESULT
ORACLE RECEIPT [--posthoc-slope-scale]`,
which adds the `comparator` record to the receipt as before. The stage
functions below are also the commands of the python-flavour cabs in
`recipes/core-*.yaml` (signatures unchanged); `environment` records whether
the frozen solver package is present in any form.
"""

import argparse
import contextlib
import importlib.metadata
import importlib.util
import json
import os
import platform
import runpy
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

from . import legacy

ROOT = Path(__file__).resolve().parents[2]
RECEIPT_SCHEMA = "snel.receipt"
# Version 2 (task P12, research/p12-rename.md): environment.rangtoy became
# environment.rang_core when the package was renamed; nothing else changed.
# Version 3 (task W4-1, research/w4-1-receipts.md): environment.rang_environment
# (every recorded `core.ENVIRONMENT` variable, null when unset, read when the
# command starts) and `source` (checkout, distribution, extension SHA256) were
# added, and `commit` is null outside a checkout (`core.checkout_root`).
# Version 4: the root crate became rang-sim, which renamed the receipt key for its
# library (now environment.rang_sim_lib) and its two recorded variables.
# Version 5 (owner decision E5-20, research/e5-prereview.md): an input the
# command modified (the MS) is listed as an output by its `listing_sha256`
# (sizes and mtimes), not a `tree_sha256` that re-read tens of GB after every
# command; the stage summaries hash the flags, gains and images written and
# name the tables and settings behind a written column.
# Version 6 (issue #315): environment.dependencies (library and IERS table
# versions), environment.cpu (model, features, SIMD level per kernel family)
# and `cwd`, the directory the command's relative paths resolve against.
# Version 7 (the rename to snelkat, 2026-12-21): the schema was `rang.receipt`,
# environment.rang_core became environment.snelkat and environment.
# rang_environment environment.snel_environment with SNEL_* names
# (`snel.legacy.modern` reads the older versions).
RECEIPT_VERSION = 7
ARCHIVE_SCHEMA = "snel.archive"
ARCHIVE_VERSION = 1
# The cab `compare` (legacy form): stage -> comparator script in examples/.
COMPARATORS = {
    "injections": "compare_core_injections.py",
    "actions": "compare_core_actions.py",
    "prospective": "compare_core_prospective.py",
    "signal": "compare_core_signal.py",
    "trend": "compare_core_trend.py",
    "imaging": "compare_core_imaging.py",
    "campaign": "check_luno_campaign.py",
}
TREND_GRID = (2, 32)
TREND_ITERATIONS = 50
# tests/conftest.py's caps (research/p10-tests.md), applied at CLI entry.
THREAD_CAPS = {
    "OPENBLAS_NUM_THREADS": "1",
    "OMP_NUM_THREADS": "1",
    "MKL_NUM_THREADS": "1",
    "XLA_FLAGS": "--xla_cpu_multi_thread_eigen=false intra_op_parallelism_threads=1",
}
THREAD_VARIABLES = (*THREAD_CAPS, "RAYON_NUM_THREADS", "NUMBA_NUM_THREADS")


def lock_set_threads(environ=None):
    """`{name: value}` that `tools/heavy_lock.py run` exported
    (`RANG_HEAVY_THREADS_SET`, issue #67) and the environment still carries."""
    environ = os.environ if environ is None else environ
    out = {}
    for item in environ.get("RANG_HEAVY_THREADS_SET", "").split(","):
        name, _, value = item.partition("=")
        if value and environ.get(name) == value:
            out[name] = value
    return out


def pin_threads(environ=None):
    """Apply THREAD_CAPS where unset, or where the value is the heavy lock's
    ceiling rather than an explicit setting; return the names this call set."""
    environ = os.environ if environ is None else environ
    ceiling = lock_set_threads(environ)
    pinned = []
    for name, value in THREAD_CAPS.items():
        if name not in environ or name in ceiling:
            environ[name] = value
            pinned.append(name)
    return pinned


def __getattr__(name):
    # Heavy imports stay out of module import so that `main` can cap the
    # thread pools before NumPy loads; these names are kept for callers.
    if name == "PATTERNS":
        from .core_injection_model import PATTERNS

        return PATTERNS
    if name == "trend_run":
        from .core_trend import run

        return run
    raise AttributeError(name)


def _snapshot(inputs):
    inputs = Path(inputs)
    return {
        p.relative_to(inputs).as_posix(): [p.stat().st_size, p.stat().st_mtime_ns]
        for p in sorted(inputs.rglob("*"))
        if p.is_file() and p.name != "table.lock"
    }


def _checkout():
    """`core.checkout_root()`: ROOT if it holds the three manifests, else None
    (an installed wheel; task W4-1). Imported late: `snel.core` loads NumPy."""
    from .core import checkout_root

    return checkout_root()


def _git(*args):
    """git in the checkout; None outside one, or when git fails."""
    root = _checkout()
    if root is None:
        return None
    try:
        return subprocess.run(
            ["git", *args],
            cwd=root,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return None


def _git_status():
    return _git("status", "--porcelain")


def _write_json(path, payload):
    Path(path).write_text(
        json.dumps(payload, indent=1, default=str) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _audited(stage, run_dir, inputs, action):
    """Run `action` and write the side-effect audit next to its result."""
    run_dir, inputs = Path(run_dir), [Path(p) for p in inputs]
    before = [_snapshot(p) for p in inputs]
    status_before = _git_status()
    started = time.perf_counter()
    result = action()
    seconds = time.perf_counter() - started
    after = [_snapshot(p) for p in inputs]
    written = sorted(p.name for p in run_dir.iterdir())
    audit = {
        "stage": stage,
        "inputs": [p.as_posix() for p in inputs],
        "input_files_checked": sum(len(b) for b in before),
        "inputs_unchanged": all(b == a for b, a in zip(before, after)),
        "git_status_unchanged": status_before == _git_status(),
        "run_dir_files": written,
        "only_result_written": written == ["result.json"],
        "seconds": seconds,
    }
    _write_json(run_dir / "side-effects.json", audit)
    summary = {
        "stage": stage,
        "seconds": seconds,
        "seconds_total": result.get("seconds_total"),
        "solves": result.get("actual_QC_solves", result.get("solves")),
        **{k: v for k, v in audit.items() if k not in ("stage", "run_dir_files")},
    }
    print(json.dumps(summary))
    return summary


# ---------------------------------------------------------------------------
# Stage functions (also the python-flavour cabs of recipes/core-*.yaml).


def injections(
    run_dir,
    prepared_dir,
    seed=19,
    strengths=(3.0, 10.0),
    patterns=None,
    iterations=50,
):
    """Injection campaign on the core (research/core-phase3.md); `patterns`
    defaults to all of `flagging_injections.PATTERNS`."""
    from . import core_injections
    from .core_injection_model import PATTERNS

    patterns = PATTERNS if patterns is None else patterns
    return _audited(
        "injections",
        run_dir,
        [prepared_dir],
        lambda: core_injections.run(
            run_dir,
            prepared_dir,
            seed=int(seed),
            strengths=tuple(float(s) for s in strengths),
            patterns=tuple(patterns),
            iterations=int(iterations),
        ),
    )


def actions(run_dir, prepared_dir, seed=29, action_count=16, iterations=50):
    """Patch-removal actions stage on the core (research/core-phase3-actions.md)."""
    from . import core_actions

    return _audited(
        "actions",
        run_dir,
        [prepared_dir],
        lambda: core_actions.run(
            run_dir,
            prepared_dir,
            seed=int(seed),
            action_count=int(action_count),
            iterations=int(iterations),
        ),
    )


def prospective(run_dir, inputs_dir, iterations=50):
    """Prospective track on the core (research/core-phase3b.md)."""
    from . import core_prospective

    return _audited(
        "prospective",
        run_dir,
        [inputs_dir],
        lambda: core_prospective.run(run_dir, inputs_dir, iterations=int(iterations)),
    )


def signal(run_dir, inputs_dir, uvw_dir, iterations=50):
    """Signal track on the core (research/core-phase3c-b.md)."""
    from . import core_signal

    return _audited(
        "signal",
        run_dir,
        [inputs_dir, uvw_dir],
        lambda: core_signal.run(
            run_dir, inputs_dir, uvw_dir, iterations=int(iterations), ported=True
        ),
    )


def build_trend_mirror(source_dir, mirror_dir):
    """Core-solved mirror of the concurrent suite (research/core-phase3-trend.md).

    The seven baselines of `examples/build_core_trend_mirror.py`: `state.npz`
    and `manifest.json` copied byte for byte, `trials/baseline/diagnostics.npz`
    and `metrics.json` from `core_solve`, and `mirror-receipt.json` with the
    phase 3 criterion 1 comparison against the archived saved baselines.
    """
    import numpy as np

    from .core_cases import CASES
    from .core_state import load_state
    from .core_workflow import core_solve

    source, mirror = Path(source_dir), Path(mirror_dir)
    if mirror.exists():
        raise FileExistsError(f"mirror directory exists: {mirror}")
    started = time.perf_counter()
    receipt = {"source": str(source), "cases": {}}
    for case in CASES:
        src = source / "experiments" / case
        dst = mirror / "experiments" / case
        (dst / "trials/baseline").mkdir(parents=True)
        for name in ("state.npz", "manifest.json"):
            shutil.copy2(src / name, dst / name)
        manifest = json.loads((dst / "manifest.json").read_text(encoding="utf-8"))
        if manifest["split_gain_intervals"] != list(TREND_GRID):
            raise ValueError("frozen 2x32 grid required")
        state = load_state(dst)
        metrics, _, _, _, diagnostics = core_solve(
            state,
            np.zeros_like(state["train"]),
            *TREND_GRID,
            TREND_ITERATIONS,
            trial="baseline",
        )
        np.savez_compressed(dst / "trials/baseline/diagnostics.npz", **diagnostics)
        solver = metrics.pop("solver")
        (dst / "trials/baseline/metrics.json").write_text(
            json.dumps(metrics, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        with np.load(src / "trials/baseline/diagnostics.npz") as saved:
            qc_gains, qc_valid = saved["gains"], saved["gain_valid"]
        valid = diagnostics["gain_valid"]
        receipt["cases"][case] = {
            "state_sha256_equal": sha256((src / "state.npz").read_bytes()).hexdigest()
            == sha256((dst / "state.npz").read_bytes()).hexdigest(),
            "gain_valid_equal": bool(np.array_equal(valid, qc_valid)),
            "max_abs_gain_diff": float(
                np.max(np.abs(diagnostics["gains"] - qc_gains)[qc_valid])
            ),
            "solver": solver,
            "seconds": metrics["seconds"],
        }
    receipt["solves"] = len(CASES)
    receipt["seconds_total"] = time.perf_counter() - started
    receipt["criterion_1_pass"] = all(
        c["state_sha256_equal"]
        and c["gain_valid_equal"]
        and c["max_abs_gain_diff"] <= 1e-6
        for c in receipt["cases"].values()
    )
    _write_json(mirror / "mirror-receipt.json", receipt)
    return receipt


def trend_mirror(mirror_dir, source_dir):
    """Build the trend mirror with the side-effect audit."""
    return _audited(
        "trend-mirror",
        mirror_dir,
        [source_dir],
        lambda: build_trend_mirror(source_dir, mirror_dir),
    )


def trend(run_dir, mirror_dir):
    """The frozen `flagging_trend.run`, unedited, on a core-solved mirror."""
    from .core_trend import run as trend_run

    return _audited(
        "trend", run_dir, [mirror_dir], lambda: trend_run(run_dir, mirror_dir)
    )


def _snel_modules():
    modules = {}
    for name, module in sorted(sys.modules.items()):
        file = getattr(module, "__file__", None)
        if (name == "snel" or name.startswith("snel.")) and file:
            # The extension module snel._core is a binary
            # (research/core-j-packaging.md): recorded, not read as text.
            binary = Path(file).suffix != ".py"
            text = "" if binary else Path(file).read_text(encoding="utf-8").lower()
            modules[name] = {
                "file": Path(file).relative_to(ROOT).as_posix()
                if Path(file).is_relative_to(ROOT)
                else file,
                "quartical_references": text.count("quartical"),
            }
            if binary:
                modules[name]["binary"] = True
    return modules


def environment(run_dir):
    """Record the interpreter and whether QuartiCal is present in any form."""
    from . import core

    distributions = sorted(
        f"{d.metadata['Name']}=={d.version}" for d in importlib.metadata.distributions()
    )
    modules = _snel_modules()
    record = {
        "python": sys.version,
        "executable": sys.executable,
        "snelkat_core_lib": os.environ.get("SNEL_CORE_LIB"),
        "snelkat_core_backend": core.backend_name(),
        "snelkat_core_library": str(core.library_path()),
        "snelkat_sim_lib": os.environ.get("SNEL_SIM_LIB"),
        "distributions": distributions,
        "quartical_distribution_installed": any(
            d.lower().startswith("quartical==") for d in distributions
        ),
        "quartical_importable": importlib.util.find_spec("quartical") is not None,
        "quartical_modules_loaded": sorted(
            m for m in sys.modules if m.split(".")[0] == "quartical"
        ),
        "goquartical_on_path": shutil.which("goquartical"),
        "snel_modules_imported": modules,
        "modules_with_quartical_references": sorted(
            m for m, v in modules.items() if v["quartical_references"]
        ),
        # Task W4-1: every recorded SNEL_* variable (null when unset).
        "snel_environment": core.environment_settings(),
    }
    _write_json(Path(run_dir) / "environment.json", record)
    print(
        json.dumps(
            {
                k: record[k]
                for k in (
                    "quartical_distribution_installed",
                    "quartical_importable",
                    "goquartical_on_path",
                    "modules_with_quartical_references",
                )
            }
        )
    )
    return record


def imaging(run_dir, archive_dir=None, export_dir=None, gridder="wstack"):
    """The imaging track replay on the core (task I, `snel.core_imaging`);
    `gridder="wgrid"` uses the exact gridder (research/df2b-wgrid.md)."""
    from . import core_imaging

    return core_imaging.run(
        run_dir,
        archive_dir=archive_dir or core_imaging.DEFAULT_ARCHIVE,
        export_dir=export_dir or core_imaging.DEFAULT_EXPORT,
        gridder=gridder,
    )


def campaign(run_dir, precondition=None, workers=8, gridder="wstack"):
    """The LUNO campaign on the core (task K, `snel.core_campaign`);
    `gridder="wgrid"` images with the exact gridder (research/df2c-campaign-gridder.md)."""
    from . import core_campaign

    result = core_campaign.run(
        run_dir, workers=workers, precondition_dir=precondition, gridder=gridder
    )
    environment(run_dir)
    return result


def _run_script(script, argv):
    """Run `examples/<script>` unchanged with `argv`; return its exit status."""
    path = ROOT / "examples" / script
    if not path.is_file():
        raise SystemExit(f"{path.as_posix()} not found: this verb needs a checkout")
    saved = sys.argv
    sys.argv = [str(path), *[str(a) for a in argv]]
    code = 0
    try:
        runpy.run_path(str(path), run_name="__main__")
    except SystemExit as exc:
        if exc.code is None or isinstance(exc.code, int):
            code = exc.code or 0
        else:
            print(exc.code, file=sys.stderr)
            code = 1
    finally:
        sys.argv = saved
    return code


def compare(stage, result, oracle, receipt, posthoc_slope_scale=False):
    """The stage's comparator on (result, oracle), with the record
    `comparator` added to its receipt (the python-flavour cab
    `snel-compare`).

    The phase 3 comparators run in `snel.core_compare` (task P9): the
    record keeps the wrapper script's path, names the engine and gives the
    engine module's SHA256. `campaign` runs the K checker script unchanged
    and records that script's SHA256, as before P9. Exits nonzero, as the
    comparator does, when the comparison fails.
    """
    from . import core_compare

    argv = [str(result), str(oracle), str(receipt)]
    if posthoc_slope_scale:
        argv.append("--posthoc-slope-scale")
    script = ROOT / "examples" / COMPARATORS[stage]
    if stage in core_compare.COMPARATORS:
        code = core_compare.main(stage, argv)
        record = {
            "script": script.relative_to(ROOT).as_posix(),
            "engine": "snel.core_compare",
            "sha256": sha256(Path(core_compare.__file__).read_bytes()).hexdigest(),
        }
    else:
        code = _run_script(COMPARATORS[stage], argv)
        record = {
            "script": script.relative_to(ROOT).as_posix(),
            "sha256": sha256(script.read_bytes()).hexdigest(),
        }
    report = json.loads(Path(receipt).read_text(encoding="utf-8"))
    report["comparator"] = {
        **record,
        "exit": code,
        "posthoc_slope_scale": bool(posthoc_slope_scale),
    }
    _write_json(receipt, report)
    if code:
        raise SystemExit(code)
    return report["comparator"]


def archive(stage, run_dir, out, status=None, comparisons=()):
    """Write a `snel.archive` (version 1) of a run directory.

    `result` is the run's `result.json`; the run's `side-effects.json`,
    `environment.json` and `receipt.json` and the CLI receipts beside the
    run directory are kept when present, and every comparator receipt named
    in `comparisons` is stored under its file name. The comparators accept
    the file as an oracle (`core_compare.unwrap`). Never overwrites.
    """
    run_dir, out = Path(run_dir), Path(out)
    if out.exists():
        raise SystemExit(f"{out.as_posix()} exists; an archive is never overwritten")
    result_path = run_dir / "result.json"
    payload = {
        "schema": ARCHIVE_SCHEMA,
        "version": ARCHIVE_VERSION,
        "stage": stage,
        "status": status,
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "commit": _commit(),
        "run_dir": run_dir.as_posix(),
        "result_sha256": _file_sha256(result_path),
        "result": json.loads(result_path.read_text(encoding="utf-8")),
        "run_files": {},
        "comparisons": {},
    }
    for name in ("side-effects.json", "environment.json", "receipt.json"):
        if (run_dir / name).is_file():
            payload["run_files"][name] = json.loads(
                (run_dir / name).read_text(encoding="utf-8")
            )
    for path in legacy.receipts(run_dir.parent, f"{run_dir.name}.*"):
        payload["run_files"][path.name] = json.loads(path.read_text(encoding="utf-8"))
    for path in map(Path, comparisons):
        payload["comparisons"][path.name] = json.loads(path.read_text(encoding="utf-8"))
    out.parent.mkdir(parents=True, exist_ok=True)
    _write_json(out, payload)
    print(json.dumps({"archive": out.as_posix(), "stage": stage, "status": status}))
    return payload


# ---------------------------------------------------------------------------
# The receipt (snel.receipt version 3).


def _commit():
    """HEAD and whether tracked files differ from it (untracked files such as
    a worktree's `outputs` link do not make a tree dirty); None outside a
    source checkout, where `_source` identifies the code (task W4-1)."""
    if _checkout() is None:
        return None
    head = _git("rev-parse", "HEAD")
    status = _git("status", "--porcelain", "--untracked-files=no")
    return {
        "head": head.strip() if head else None,
        "dirty": bool(status.strip()) if status is not None else None,
    }


def _file_sha256(path):
    digest = sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


_REPLACE_RETRY_S = 2.0


def _retry_while_replaced(call):
    deadline = time.monotonic() + _REPLACE_RETRY_S
    delay = 0.001
    while True:
        try:
            return call()
        except PermissionError:
            if os.name != "nt" or time.monotonic() >= deadline:
                raise
            time.sleep(delay)
            delay = min(2 * delay, 0.05)


def _file_entry(path, content):
    stat = path.stat()
    if content:
        return stat, _file_sha256(path)
    return stat, f"{stat.st_size}:{stat.st_mtime_ns}"


def _path_record(path, content, *, threads=1):
    """A path as a receipt entry: a file by its content SHA256; a directory
    by a SHA256 over the POSIX relative path and either the content SHA256
    (`tree_sha256`, with `content`) or the size and mtime (`listing_sha256`)
    of every file, sorted by path."""
    path = Path(path)
    record = {"path": path.as_posix()}
    if path.is_file():
        record.update(kind="file", bytes=path.stat().st_size, sha256=_file_sha256(path))
        return record
    listed = sorted(
        (p for p in path.rglob("*") if p.is_file()),
        key=lambda p: p.relative_to(path).as_posix(),
    )

    # Another process may write in the directory while it is walked: the MCP
    # job file lives in `<run>/mcp/jobs/` and its runner replaces it through
    # `<job>.json.tmp` while the run starts (issue 438). A file that vanishes
    # between the listing and its read is left out; each file is statted once.
    # On Windows a file in the middle of a replace refuses to open
    # (PermissionError) for a moment: that read is retried for a short while.
    def read(p):
        try:
            return _retry_while_replaced(lambda: _file_entry(p, content))
        except FileNotFoundError:
            return None

    if content and threads != 1:
        from . import core_tasks

        entries = core_tasks.map_file_hashes(read, listed, threads)
    else:
        entries = map(read, listed)
    digest, files, total = sha256(), 0, 0
    for p, result in zip(listed, entries, strict=True):
        if result is None:
            continue
        stat, entry = result
        digest.update(p.relative_to(path).as_posix().encode())
        digest.update(entry.encode())
        files += 1
        total += stat.st_size
    record.update(kind="directory", files=files, bytes=total)
    record["tree_sha256" if content else "listing_sha256"] = digest.hexdigest()
    return record


def _extension():
    try:
        spec = importlib.util.find_spec("snel._core")
    except (ImportError, ValueError):
        spec = None
    if spec is None or not spec.origin:
        return None
    origin = Path(spec.origin)
    return {"path": origin.as_posix(), "sha256": _file_sha256(origin)}


def _distribution_version():
    try:
        return importlib.metadata.version("snelkat")
    except importlib.metadata.PackageNotFoundError:
        return None


def _snel_environment():
    """Every recorded `core.ENVIRONMENT` variable, None when unset (W4-1)."""
    from .core import environment_settings

    return environment_settings()


def _source():
    """What code ran (task W4-1): the checkout, or None for an installed
    package, whose distribution version and extension SHA256 identify it."""
    root = _checkout()
    extension = _extension()
    return {
        "checkout": root.as_posix() if root is not None else None,
        "distribution": "snelkat",
        "version": _distribution_version(),
        "extension_sha256": extension["sha256"] if extension else None,
    }


# Distributions whose version can change a result (issue 315): always
# recorded (None when not installed) ...
RECEIPT_DISTRIBUTIONS = ("numpy", "astropy", "astropy-iers-data", "pyyaml")
# ... and, by import name, those recorded only when the command imported them.
RECEIPT_OPTIONAL_DISTRIBUTIONS = {
    "scipy": "scipy",
    "xarray": "xarray",
    "zarr": "zarr",
    "katdal": "katdal",
    "dask": "dask",
    "distributed": "distributed",
    "casacore": "python-casacore",
    "jax": "jax",
    "onnxruntime": "onnxruntime",
    "katbeam": "katbeam",
    "eidos": "eidos",
}


def _distribution(name):
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def _dependency_versions():
    """Versions of the libraries that can change a result: the core ones
    always, the optional ones when this process imported them (issue 315).
    `astropy-iers-data` is the bundled IERS table the parallactic angle and
    apparent coordinates use (auto download is off in `cal_pol`)."""
    versions = {name: _distribution(name) for name in RECEIPT_DISTRIBUTIONS}
    for module, name in RECEIPT_OPTIONAL_DISTRIBUTIONS.items():
        if module in sys.modules:
            versions[name] = _distribution(name)
    return versions


def _cpu_model():
    """The CPU's model name, or None when the platform does not say."""
    try:
        for line in (
            Path("/proc/cpuinfo")
            .read_text(encoding="utf-8", errors="replace")
            .splitlines()
        ):
            if line.startswith(("model name", "Model\t", "Hardware")):
                return line.split(":", 1)[1].strip() or None
    except OSError:
        pass
    return platform.processor() or None


def _cpu_record():
    """CPU model, the x86-64 features the kernels dispatch on and the level
    each dispatched kernel family chose (issue 315; every level gives the
    same bits, so this says which code ran)."""
    record = {"model": _cpu_model(), "features": None, "simd": None}
    try:
        from . import _core

        dispatch = _core.simd_dispatch()
    except (ImportError, AttributeError):
        return record
    record["features"] = list(dispatch["features"])
    record["simd"] = dict(dispatch["levels"])
    return record


def _environment_record(pinned, snel_environment=None):
    """The receipt's `environment`; `snel_environment` is the registry
    snapshot taken when the command started (read now when None)."""
    version = _distribution_version()
    if snel_environment is None:
        snel_environment = _snel_environment()
    return {
        "python": sys.version,
        "executable": Path(sys.executable).as_posix(),
        "platform": platform.platform(),
        "system": platform.system(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count(),
        "snelkat": version,
        "extension": _extension(),
        "dependencies": _dependency_versions(),
        "cpu": _cpu_record(),
        "threads": {name: os.environ.get(name) for name in THREAD_VARIABLES},
        "threads_pinned_by_cli": pinned,
        "snel_environment": snel_environment,
    }


class Receipt:
    """Snapshot a command's path arguments, then write its receipt.

    An argument that names an existing path before the command is an input
    (recorded by `listing_sha256`, cheap for large trees); one that exists
    only afterwards is an output (content hashes); an input that changed is
    also listed as an output with `modified`, by its listing hash again
    (owner decision E5-20); the stage summaries hash the flags, gains and
    images written.
    """

    def __init__(self, command, stage, verb, paths, pinned):
        self.command, self.stage, self.verb = command, stage, verb
        self.pinned = pinned
        self.hash_threads = None if stage == "selfcal" else 1
        self.paths = [str(a) for a in paths if a and not str(a).startswith("-")]
        self.before = {
            p: _path_record(p, content=False) for p in self.paths if Path(p).exists()
        }
        self.started = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.cwd = Path.cwd().as_posix()
        self.snel_environment = _snel_environment()
        self.clock = time.perf_counter()

    def record(self, exit_code, verdict=None, extra=None):
        from . import rusage

        wall = time.perf_counter() - self.clock
        inputs, outputs = [], []
        for p in dict.fromkeys(self.paths):
            if not Path(p).exists():
                continue
            if p not in self.before:
                outputs.append(_path_record(p, content=True, threads=self.hash_threads))
                continue
            inputs.append(self.before[p])
            if _path_record(p, content=False) != self.before[p]:
                outputs.append({**_path_record(p, content=False), "modified": True})
        return {
            "schema": RECEIPT_SCHEMA,
            "version": RECEIPT_VERSION,
            "command": self.command,
            "stage": self.stage,
            "verb": self.verb,
            "started_utc": self.started,
            "cwd": self.cwd,
            "commit": _commit(),
            "source": _source(),
            "environment": _environment_record(self.pinned, self.snel_environment),
            "inputs": inputs,
            "outputs": outputs,
            "timings": {
                "wall_seconds": wall,
                "cpu_seconds": rusage.cpu_seconds(),
                "peak_rss_mb": rusage.peak_rss_mb(),
            },
            "exit": exit_code,
            "verdict": verdict,
            **(extra or {}),
        }

    def write(self, path, exit_code, verdict=None, extra=None):
        receipt = self.record(exit_code, verdict, extra)
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        _write_json(path, receipt)
        print(f"snel: receipt {path.as_posix()}", file=sys.stderr)
        return receipt


def default_receipt(primary, verb):
    """`<primary>.<verb>.snel-receipt.json` beside the primary output (a
    directory, or a file without its suffix): beside, not inside, a run
    directory that the command creates."""
    primary = Path(primary)
    stem = primary.stem if primary.suffix and not primary.is_dir() else primary.name
    return primary.parent / f"{stem}.{verb}.snel-receipt.json"


# ---------------------------------------------------------------------------
# The stage table.


def _positional(argv):
    return [a for a in argv if not a.startswith("-")]


def _first(argv):
    return _positional(argv)[0]


def _last(argv):
    return _positional(argv)[-1]


def _third(argv):
    return _positional(argv)[2]


def _function(function, configure):
    """A verb that calls a stage function with argparse-parsed arguments."""
    return {"kind": "function", "function": function, "configure": configure}


def _engine(name, primary):
    """`compare` through `snel.core_compare` (the script's arguments)."""
    return {"kind": "engine", "name": name, "primary": primary}


def _script(script, primary=_last, note=None):
    """A driver in examples/ run unchanged (the script's arguments)."""
    return {"kind": "script", "script": script, "primary": primary, "note": note}


def _configure_injections(p):
    from .core_injection_model import PATTERNS

    p.add_argument("run_dir")
    p.add_argument("prepared_dir")
    p.add_argument("--seed", type=int, default=19)
    p.add_argument("--strengths", type=float, nargs="+", default=[3.0, 10.0])
    p.add_argument("--patterns", nargs="+", default=list(PATTERNS))
    p.add_argument("--iterations", type=int, default=50)


def _configure_actions(p):
    p.add_argument("run_dir")
    p.add_argument("prepared_dir")
    p.add_argument("--seed", type=int, default=29)
    p.add_argument("--action-count", type=int, default=16)
    p.add_argument("--iterations", type=int, default=50)


def _configure_prospective(p):
    p.add_argument("run_dir")
    p.add_argument("inputs_dir")
    p.add_argument("--iterations", type=int, default=50)


def _configure_signal(p):
    p.add_argument("run_dir")
    p.add_argument("inputs_dir")
    p.add_argument("uvw_dir")
    p.add_argument("--iterations", type=int, default=50)


def _configure_mirror(p):
    p.add_argument("mirror_dir")
    p.add_argument("source_dir")


def _configure_trend(p):
    p.add_argument("run_dir")
    p.add_argument("mirror_dir")


def _configure_imaging(p):
    p.add_argument("run_dir")
    p.add_argument("--archive-dir")
    p.add_argument("--export-dir")
    p.add_argument("--gridder", choices=("wstack", "wgrid"), default="wstack")


def _configure_campaign(p):
    p.add_argument("run_dir")
    p.add_argument("--precondition")
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--gridder", choices=("wstack", "wgrid"), default="wstack")


def _configure_environment(p):
    p.add_argument("run_dir")


def _configure_archive(p):
    p.add_argument("run_dir", help="the run directory holding result.json")
    p.add_argument("out", help="the archive file to write (never overwritten)")
    p.add_argument("--status", help="the archive's status line")
    p.add_argument(
        "--compare",
        dest="comparisons",
        action="append",
        default=[],
        metavar="RECEIPT",
        help="a comparator receipt to keep (repeatable)",
    )


ARCHIVE = {"kind": "archive", "configure": _configure_archive}

STAGES = {
    "injections": {
        "help": "injection campaign (research/core-phase3.md)",
        "run": _function(injections, _configure_injections),
        "compare": _engine("injections", _third),
        "archive": ARCHIVE,
    },
    "actions": {
        "help": "patch-removal actions stage (research/core-phase3-actions.md)",
        "run": _function(actions, _configure_actions),
        "compare": _engine("actions", _third),
        "archive": ARCHIVE,
    },
    "prospective": {
        "help": "prospective track (research/core-phase3b.md)",
        "run": _function(prospective, _configure_prospective),
        "compare": _engine("prospective", _third),
        "archive": ARCHIVE,
    },
    "signal": {
        "help": "signal track (research/core-phase3c-b.md)",
        "run": _function(signal, _configure_signal),
        "compare": _engine("signal", _third),
        "archive": ARCHIVE,
    },
    "trend": {
        "help": "trend track on a core-solved mirror (research/core-phase3-trend.md)",
        "mirror": _function(trend_mirror, _configure_mirror),
        "run": _function(trend, _configure_trend),
        "compare": _engine("trend", _third),
        "archive": ARCHIVE,
    },
    "imaging": {
        "help": "imaging track replay, task I (research/core-i-imaging-replay.md)",
        "run": _function(imaging, _configure_imaging),
        "replay": _script("run_core_imaging.py", _first, "run plus both comparisons"),
        "compare": _engine("imaging", _third),
        "archive": ARCHIVE,
        "legacy-archive": _script("archive_core_imaging.py"),
    },
    "campaign": {
        "help": "LUNO campaign, task K (research/core-k-luno-campaign.md)",
        "run": _function(campaign, _configure_campaign),
        "precondition": _script("precondition_luno_campaign.py"),
        "compare": _script("check_luno_campaign.py", note="the K checker"),
        "archive": ARCHIVE,
        "legacy-archive": _script("archive_luno_campaign.py"),
    },
    "campaign-array": {
        "help": "LUNO whole-array campaign, task L1 (research/luno-array-campaign.md)",
        "run": _script("run_luno_array.py", _first, "--gridder wstack|wgrid"),
        "precondition": _script("precondition_luno_array.py"),
        "compare": _script("check_luno_array.py", note="the L1 checker"),
        "archive": ARCHIVE,
        "legacy-archive": _script("archive_luno_array.py"),
    },
    "campaign-1830": {
        "help": "PKS 1830 campaign, task L2 (research/luno-1830-campaign.md)",
        "fetch": _script("fetch_luno_1830.py", _first),
        "run": _script("run_luno_1830.py", _first, "--gridder wstack|wgrid"),
        "precondition": _script("precondition_luno_1830.py"),
        "compare": _script("check_luno_1830.py", note="the L2 checker"),
        "archive": ARCHIVE,
        "legacy-archive": _script("archive_luno_1830.py"),
    },
    "campaign-fieldmodel": {
        "help": "PKS 1934-638 field-model arms, task L1-M (research/l1-model-completeness.md)",
        "fetch": _script("fetch_l1m.py", _first),
        "run": _script("run_l1m.py", _first, "--gridder wstack|wgrid"),
        "compare": _script("check_l1m.py", _first, "the L1-M checker"),
        "archive": ARCHIVE,
        "legacy-archive": _script("archive_l1m.py"),
    },
    "wgridder": {
        "help": "exact w-gridder ported from ducc0, task DF1 (research/df1-wgridder.md)",
        # Modes item0 | gates | threads put the output first or second: pass
        # --receipt PATH until the comparator is on the engine (P11 follow-up).
        "compare": _script("compare_core_wgridder.py", note="item0 | gates | threads"),
        "archive": ARCHIVE,
    },
    "flags": {
        "help": "Tricolour strategies, task D (research/core-d-tricolour.md)",
        "run": _script("run_core_flags.py"),
        "compare": _engine("flags", _last),
        "archive": ARCHIVE,
    },
    "weights": {
        "help": "imaging weights and Stokes I, task B (research/core-b-weighting.md)",
        "compare": _engine("weights", _first),
    },
    "gridder": {
        "help": "w-stacking gridder, task C (research/core-c-gridder.md)",
        "run": _script("run_core_gridder.py"),
        "compare": _engine("gridder", _third),
        "archive": ARCHIVE,
    },
    "ms": {
        "help": "Measurement Set reader, task E (research/core-e-ms-reader.md)",
        "compare": _script("check_ms_reader.py", note="the E checker"),
    },
    "meerkat": {
        "help": "MeerKAT MVFv4 archives through katdal, task MK1 (research/mk1-katdal.md)",
        "fetch": _script("fetch_meerkat_mvf.py", _first),
        "compare": _script("check_meerkat_loader.py", _first, "the MK1 checker"),
    },
    "section6": {
        "help": "zarr-to-survey chain (research/core-section6.md)",
        "run": _script("prototype_section6.py"),
        "compare": _script("check_section6.py", note="the section 6 checker"),
        "archive": ARCHIVE,
    },
    "backends": {
        "help": "two suite directories, file by file (research/core-j-packaging.md)",
        "compare": _engine("backends", _third),
    },
    "bench": {
        "help": "benchmarks (research/core-f-performance.md, p1-p6)",
        "f": _script("bench_core_f.py"),
        "p1": _script("bench_p1_solver.py"),
        "p2": _script("bench_p2_gridder.py"),
        "p3": _script("bench_p3_flags.py"),
        "p4": _script("bench_p4_eigen.py"),
        "p5": _script("bench_p5_memory.py"),
        "p6": _script("bench_p6_hotspots.py"),
    },
}
# Research commands without verbs (`snel research NAME`).
RESEARCH_TOP_LEVEL = {
    "environment": "RUN_DIR: record the interpreter and the frozen solver's absence",
    "compare": "STAGE RESULT ORACLE RECEIPT: legacy form (adds `comparator`)",
    "trend-mirror": "MIRROR SOURCE: legacy form of `trend mirror`",
}
# The commands for a user's own Measurement Set (task W2).
USER_COMMANDS = {
    "flag": "CONFIG MS: flag with the Tricolour port, writing FLAG (an MSv4 store too)",
    "calibrate": "CONFIG MS: solve the calibration terms, writing tables (an MSv4 store too: complex terms)",
    "apply": "CONFIG MS: apply the complex solutions, writing CORRECTED_DATA (an MSv4 store too)",
    "image": "CONFIG MS: image with gemclean (an MSv4 store too, read only)",
    "selfcal": "CONFIG MS: self-calibrate in rounds (image, model, solve, apply)",
    "run": "CONFIG MS: the stages of run.stages in order, resuming",
}
# Other top-level commands.
TOP_LEVEL = {
    "config": "defaults | check CONFIG [MS] | from-caracal CARACAL.yml: the configuration schema",
    "example": "ms-to-image DIR: write a worked example (data and configuration)",
    "ingest": "SOURCE OUT.ms: a MeerKAT MVF archive into an MS, as mvftoms.py (needs [meerkat])",
    "sdp-cal": "SOURCE MS OUT: SDP's K, B, G solutions as CASA tables for the MS (needs [meerkat])",
    "listobs": "MS [--json] [--listfile PATH]: summarise an MS as CASA's listobs",
    "split": "MS OUT [--field F] [--chanbin N] [--timebin S]: select and average into a new MS",
    "flagdata": "MS [key=value ...]: CASA's flagdata modes, CASA's keywords",
    "flagversions": "MS list | save NAME | restore NAME | delete NAME: as CASA's flagmanager",
    "weightversions": "MS list | restore [NAME]: the weights saved before snelkat changed them",
    "mask": "IMAGE [-o MASK] [-t SIGMA ...]: a clean mask from a restored image (breizorro)",
    "pbcor": "IMAGE OUT [--beam katbeam|mauch]: divide a restored image by the primary beam",
    "mosaic": "OUT IMAGE... [--beam katbeam|mauch]: a beam-squared-weighted linear mosaic",
    "line": "VERB MS ...: spectral-line steps (snel line -h)",
    "lightcurve": "MS --position RA,DEC --out DIR: residual snapshot light curves",
    "research": "STAGE VERB ARGS...: the research chains (snel research -h)",
    "check": "[--rust | --python | --all]: the full local checks, portable",
    "formats": "check PATH | convert IN OUT: read and write the tools' formats",
    "mcp": "[--allow-write] [--root DIR]: serve these tools to an agent (MCP, stdio)",
    "watch": "PATH... [--once] [--json]: follow run or output directories, read-only",
    "report": "RUN [--out DIR] [--no-ms]: report.json and a static report.html of a run",
    "replay": "RECEIPT --into DIR [--input RECORDED=PATH] [--check]: rerun a receipt's "
    "command and compare its outputs",
    "qa": "IMAGE [--racs F] [--nvss F] [--sumss F]: astrometry and flux scale against "
    "survey catalogues",
    "stability": "K --out DIR [--amplitude A] -- GEMCLEAN ARGS: how far a clean moves "
    "under input changes far below the noise",
    "polfromgain": "MS TABLE [--caltable OUT]: a calibrator's Q, U from a G table (CASA's polfromgain)",
    "spool": "submit | status | stop SPOOL: spool workers, local or by Slurm or PBS",
    "dask": "script CONFIG: the Dask executor's Slurm or PBS worker job script",
}
# The stage functions that `run` (and `trend mirror`) call, looked up at call
# time; the cabs call the same functions.
COMMANDS = {
    "injections": injections,
    "actions": actions,
    "prospective": prospective,
    "signal": signal,
    "trend-mirror": trend_mirror,
    "trend": trend,
    "environment": environment,
    "imaging": imaging,
    "campaign": campaign,
}


def usage():
    lines = [
        "usage: snelkat [--receipt PATH | --no-receipt] [--no-pin-threads]"
        + " COMMAND ...",
        "",
        "commands for a Measurement Set (each takes a config.yaml and an MS):",
    ]
    lines += [f"  {name:15s} {text}" for name, text in USER_COMMANDS.items()]
    lines += ["", "other commands:"]
    lines += [f"  {name:15s} {text}" for name, text in TOP_LEVEL.items()]
    lines += [
        "",
        "`snel COMMAND -h` describes a command. `snel config defaults`",
        "prints every configuration key with its default.",
    ]
    return "\n".join(lines)


def research_usage():
    lines = [
        "usage: snelkat [--receipt PATH | --no-receipt] [--no-pin-threads]"
        + " research STAGE VERB ARGS...",
        "",
        "stages and verbs:",
    ]
    for stage, entry in STAGES.items():
        verbs = " | ".join(v for v in entry if v != "help")
        lines += [f"  {stage:15s} {verbs}", f"  {'':15s} {entry['help']}"]
    lines += ["", "other research commands:"]
    lines += [f"  {name:15s} {text}" for name, text in RESEARCH_TOP_LEVEL.items()]
    lines += [
        "",
        "`snel research STAGE -h` describes a stage's verbs. `compare` takes",
        "the arguments of examples/compare_core_<stage>.py or of the stage's checker.",
    ]
    return "\n".join(lines)


def stage_usage(stage):
    entry = STAGES[stage]
    lines = [f"usage: snel research {stage} VERB ARGS...", "", entry["help"], ""]
    for verb, spec in entry.items():
        if verb == "help":
            continue
        if spec["kind"] == "script":
            text = f"examples/{spec['script']}, unchanged"
            if spec["note"]:
                text += f" ({spec['note']})"
        elif spec["kind"] == "engine":
            text = (
                f"snel.core_compare {spec['name']!r}: the arguments of "
                f"examples/compare_core_{spec['name']}.py"
            )
        elif spec["kind"] == "archive":
            text = "RUN_DIR OUT.json [--status S] [--compare RECEIPT]: a snel.archive"
        else:
            text = f"snel.core_cli.{spec['function'].__name__} (-h for arguments)"
        lines.append(f"  {verb:15s} {text}")
    return "\n".join(lines)


def _usage_error(text):
    """A command line snelkat cannot parse: the message and the usage on
    stderr, exit 2 as argparse and the refusals (E5-40)."""
    print(f"snel: {text}\n\n{usage()}", file=sys.stderr)
    raise SystemExit(2)


def _global_options(argv):
    """Pop the global options from the front of argv."""
    options = {"receipt": None, "no_receipt": False, "pin": True, "version": False}
    while argv and argv[0].startswith("-") and argv[0] not in ("-h", "--help"):
        flag = argv.pop(0)
        if flag in ("--version", "-V"):
            options["version"] = True
        elif flag == "--no-pin-threads":
            options["pin"] = False
        elif flag == "--no-receipt":
            options["no_receipt"] = True
        elif flag == "--receipt":
            if not argv:
                _usage_error("--receipt needs a PATH")
            options["receipt"] = argv.pop(0)
        elif flag.startswith("--receipt="):
            options["receipt"] = flag.split("=", 1)[1]
        else:
            _usage_error(f"unknown option {flag}")
    if os.environ.get("SNEL_PIN_THREADS") == "0":
        options["pin"] = False
    return options


def _legacy(argv):
    """Map the pre-P9 forms onto STAGE VERB ARGS."""
    if argv[0] == "trend-mirror":
        return ["trend", "mirror", *argv[1:]]
    stage = argv[0]
    if (
        stage in STAGES
        and "run" in STAGES[stage]
        and len(argv) > 1
        and argv[1] not in STAGES[stage]
        and argv[1] not in ("-h", "--help")
    ):
        return [stage, "run", *argv[1:]]
    return argv


def _parse(prog, configure, args):
    parser = argparse.ArgumentParser(prog=prog)
    configure(parser)
    return vars(parser.parse_args(args))


def _finish(options, receipt, primary, verb, code, verdict=None):
    if options["no_receipt"] or not (options["receipt"] or primary):
        return
    receipt.write(options["receipt"] or default_receipt(primary, verb), code, verdict)


def _call(options, receipt, primary, verb, function, kwargs):
    """Call a package function, writing the receipt whatever happens."""
    try:
        result = function(**kwargs)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
        _finish(options, receipt, primary, verb, code)
        raise
    except BaseException as exc:
        _finish(options, receipt, primary, verb, f"exception: {type(exc).__name__}")
        raise
    _finish(options, receipt, primary, verb, 0)
    return result


def _legacy_compare(argv, options, pinned):
    parser = argparse.ArgumentParser(prog="snel research compare")
    parser.add_argument("compare_stage", choices=sorted(COMPARATORS))
    parser.add_argument("result")
    parser.add_argument("oracle")
    parser.add_argument("receipt")
    parser.add_argument("--posthoc-slope-scale", action="store_true")
    args = parser.parse_args(argv)
    receipt = Receipt(
        ["snel", "research", "compare", *argv],
        args.compare_stage,
        "compare",
        [args.result, args.oracle, args.receipt],
        pinned,
    )
    return _call(
        options,
        receipt,
        args.receipt,
        "compare",
        compare,
        {
            "stage": args.compare_stage,
            "result": args.result,
            "oracle": args.oracle,
            "receipt": args.receipt,
            "posthoc_slope_scale": args.posthoc_slope_scale,
        },
    )


def _check(args, options, pinned):
    """`snel check`: `snel.check`, plus a receipt only when
    `--receipt PATH` is given (a check has no output to sit beside); its
    verdict counts each step's exit status."""
    import tempfile

    from . import check

    if not options["receipt"] or options["no_receipt"]:
        code = check.main(args)
        if code:
            raise SystemExit(code)
        return None
    receipt = Receipt(["snel", "check", *args], "check", None, [], pinned)
    scratch = None
    if "--json" in args:
        steps_json = Path(args[args.index("--json") + 1])
    else:
        handle, scratch = tempfile.mkstemp(suffix=".json")
        os.close(handle)
        steps_json = Path(scratch)
        args = [*args, "--json", scratch]
    try:
        code = check.main(args)
    except SystemExit as exc:
        receipt.write(options["receipt"], exc.code)
        raise
    finally:
        steps = (
            json.loads(steps_json.read_text(encoding="utf-8"))["steps"]
            if steps_json.is_file() and steps_json.stat().st_size
            else []
        )
        if scratch:
            Path(scratch).unlink(missing_ok=True)
    verdict = {
        "passed": code == 0,
        "failures": sum(1 for s in steps if s["status"]),
        "counts": {
            "steps": {s["step"]: s["status"] for s in steps},
            "wall_seconds": {s["step"]: s["wall_seconds"] for s in steps},
        },
    }
    receipt.write(options["receipt"], code, verdict)
    if code:
        raise SystemExit(code)
    return verdict


def main(argv=None):
    """The `snel` console script: 0, or SystemExit with the status."""
    dispatch(argv)
    return 0


def _configure_pipeline(name):
    def configure(p):
        p.add_argument("config", help="the configuration (snel config defaults)")
        p.add_argument(
            "ms",
            help="the Measurement Set, written in place (flag, calibrate, apply, image "
            "and run: or an MSv4 store, those stages only)",
        )
        p.add_argument(
            "--run-dir",
            help="the run directory with state.json (default: <ms>.snel-run beside the MS)",
        )
        if name == "run":
            p.add_argument(
                "--force",
                action="append",
                default=[],
                metavar="STAGE",
                choices=[*CONFIG_STAGES, "average", "all"],
                help="run a finished stage of run.stages again (repeatable; "
                "all: every stage of run.stages; average: write average.out "
                "again)",
            )
        else:
            p.add_argument(
                "--force",
                action="store_true",
                help="run the stage again if it finished",
            )
        p.add_argument(
            "--keep-stale-code",
            action="store_true",
            help="keep a finished stage made by a snelkat version before a release "
            "that changed its outputs, instead of running it again (issue #272)",
        )
        p.add_argument(
            "--strict-inputs",
            action="store_true",
            help="refuse, instead of warning, when the MS changed after the last "
            "finished stage (a write outside snelkat; issue #276)",
        )

    return configure


CONFIG_STAGES = ("flag", "calibrate", "apply", "image", "selfcal", "line")


def _pipeline(argv, options, pinned):
    """`snel flag | calibrate | apply | image | selfcal | run`."""
    name = argv[0]
    prog = f"snel {name}"
    parser = argparse.ArgumentParser(
        prog=prog,
        description=USER_COMMANDS[name].split(": ", 1)[1]
        + ". Validates the configuration for the stages it runs first. A finished "
        "stage is skipped, or refused when its configuration or the contents of "
        "its input files (strategy, sky model, masks) changed, unless forced. A "
        "failed or stale one runs again; a finished one made by a version before "
        "a release that changed its outputs is stale.",
    )
    _configure_pipeline(name)(parser)
    args = parser.parse_args(argv[1:])
    from . import core_config, core_pipeline

    ms = Path(args.ms)
    run_dir = Path(args.run_dir) if args.run_dir else core_pipeline.default_run_dir(ms)
    paths = [args.config, str(ms), str(ms) + ".flagversions", str(run_dir)]
    receipt = Receipt(["snel", *argv], name, None, paths, pinned)
    when = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    attempts_before = _stage_attempts(run_dir)

    def finish(code):
        if options["no_receipt"]:
            return
        if options["receipt"]:
            receipt.write(options["receipt"], code)
        elif run_dir.is_dir():
            path = run_dir / "receipts" / f"{name}-{when}.snel-receipt.json"
            n = 1
            while path.exists():  # two commands in one second
                n += 1
                path = path.with_name(f"{name}-{when}-{n}.snel-receipt.json")
            extra = _receipt_attempts(run_dir, attempts_before, path.name)
            receipt.write(path, code, extra=extra)
            _update_receipt_index(run_dir, path.name, code, extra)

    def log(text):
        print(text, file=sys.stderr, flush=True)

    try:
        raw = core_config.load(args.config)
        config, errors = core_config.resolve(raw)
        if name == "run":
            stages = list(config["run"]["stages"]) if not errors else []
            force = args.force
            outside = [
                s for s in force if s not in ("all", "average") and s not in stages
            ]
            if not errors and outside:
                raise core_pipeline.Refused(
                    f"--force {', '.join(outside)}: not in run.stages "
                    f"({', '.join(stages) or 'empty'}); add it there, or run "
                    f"snel {outside[0]} CONFIG MS --force"
                )
            if not errors and not stages:
                raise core_pipeline.Refused("run.stages is empty: nothing to run")
            if not errors and "average" in force:
                if not core_pipeline.average_on(config):
                    raise core_pipeline.Refused(
                        "--force average: averaging is off (average.chanbin and "
                        "average.timebin)"
                    )
                if set(stages) == {"flag"}:
                    raise core_pipeline.Refused(
                        "--force average: run.stages has no stage after flag, so "
                        "nothing is averaged"
                    )
        else:
            stages, force = [name], ([name] if args.force else [])
        if core_pipeline.is_store(ms):  # before the stages' keys are checked
            core_pipeline.refuse_store_stages(ms, stages)
        config = core_config.validate(raw, stages, source=Path(args.config))
        if name == "selfcal":
            receipt.hash_threads = core_pipeline.selfcal_hash_threads(config)
        common = {
            "force": [s for s in force if s != "average"],
            "log": log,
            "keep_stale_code": args.keep_stale_code,
            "strict_inputs": args.strict_inputs,
        }
        if name == "run" and core_pipeline.average_on(config):
            # research/flag-then-average-399.md: flag at the MS's own
            # resolution, average, then the later stages on the average.
            before = [s for s in stages if s == "flag"]
            after = [s for s in stages if s != "flag"]
            state = None
            if before:
                state = core_pipeline.execute(
                    config, args.config, ms, before, run_dir=run_dir, **common
                )
            if after:
                if state is None:
                    state = core_pipeline.RunDir(run_dir, ms).load()
                out, _ = core_pipeline.average(
                    config,
                    ms,
                    force="average" in force or "all" in force,
                    log=log,
                    run_state=state,
                )
                log(f"snel run: {', '.join(after)} on {out}")
                state = core_pipeline.execute(
                    config, args.config, out, after, run_dir=None, **common
                )
        else:
            state = core_pipeline.execute(
                config, args.config, ms, stages, run_dir=run_dir, **common
            )
    except (core_config.ConfigError, core_pipeline.Refused) as exc:
        finish(2)
        print(f"snel {name}: refused\n{exc}", file=sys.stderr)
        raise SystemExit(2) from None
    except core_pipeline.StageFailed as exc:
        finish(1)
        print(f"snel {name}: failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from None
    except BaseException as exc:
        finish(f"exception: {type(exc).__name__}")
        raise
    finish(0)
    return state


RECEIPT_INDEX = "index.json"


def _stage_attempts(run_dir):
    """{stage: (attempts, status)} of a run directory's state, or {}."""
    try:
        state = json.loads((Path(run_dir) / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {
        stage: (int(entry.get("attempts") or 0), entry.get("status"))
        for stage, entry in (state.get("stages") or {}).items()
    }


def read_receipt_index(run_dir):
    """A run directory's receipt index (issue #280), or None."""
    try:
        text = (Path(run_dir) / "receipts" / RECEIPT_INDEX).read_text(encoding="utf-8")
        return legacy.modern(json.loads(text))
    except (OSError, ValueError):
        return None


def _receipt_attempts(run_dir, before, name):
    """The receipt keys of a pipeline command (issue #280): `attempts`, the
    attempt number of each stage this command ran (one whose attempts in
    state.json went up), and `supersedes`, the receipt that held each of
    those stages before, from the index."""
    after = _stage_attempts(run_dir)
    ran = {
        stage: attempts
        for stage, (attempts, _) in after.items()
        if attempts > before.get(stage, (0, None))[0]
    }
    index = read_receipt_index(run_dir) or {}
    held = index.get("stages") or {}
    supersedes = {
        stage: held[stage]["receipt"]
        for stage in ran
        if stage in held and held[stage].get("receipt") != name
    }
    return {"attempts": ran, "supersedes": supersedes}


def _update_receipt_index(run_dir, name, code, extra):
    """`<run>/receipts/index.json` (issue #280): every pipeline receipt in
    order with the stage attempts it ran, and per stage the one receipt that
    counts, the last one that ran it, with that attempt and the stage's
    status now. A resumed run then has one current receipt per stage, as an
    uninterrupted one."""
    index = read_receipt_index(run_dir) or {
        "schema": "snel.receipt-index",
        "version": 1,
        "receipts": [],
        "stages": {},
    }
    index["receipts"].append(
        {"receipt": name, "exit": code, "attempts": extra["attempts"]}
    )
    for stage, attempt in extra["attempts"].items():
        index["stages"][stage] = {"receipt": name, "attempt": attempt}
    for stage, (_, status) in _stage_attempts(run_dir).items():
        if stage in index["stages"]:
            index["stages"][stage]["status"] = status
    path = Path(run_dir) / "receipts" / RECEIPT_INDEX
    tmp = path.with_name(path.name + ".tmp")
    _write_json(tmp, index)
    os.replace(tmp, path)


def _configure_config(p):
    sub = p.add_subparsers(dest="action", required=True)
    sub.add_parser("defaults", help="print every key with its default and comment")
    sub.add_parser(
        "from-caracal",
        help="a configuration from a CARACal one (snel config from-caracal -h)",
    )
    check = sub.add_parser("check", help="validate a configuration")
    check.add_argument("config")
    check.add_argument("ms", nargs="?", help="also resolve its fields against this MS")
    check.add_argument(
        "--stage",
        action="append",
        default=[],
        choices=CONFIG_STAGES,
        help="check for these stages (default: run.stages; repeatable)",
    )
    check.add_argument(
        "--all",
        action="store_true",
        help="check for every stage, not only run.stages: refuses what this "
        "configuration sets that any stage cannot run yet",
    )


def _config_command(argv):
    """`snel config defaults | check`: no receipt (nothing is written)."""
    if argv[:1] == ["from-caracal"]:
        from . import caracal_config

        return caracal_config.main(argv[1:])
    args = argparse.ArgumentParser(prog="snel config")
    _configure_config(args)
    args = args.parse_args(argv)
    from . import core_config

    if args.action == "defaults":
        sys.stdout.write(core_config.defaults_yaml())
        return None
    from . import core_pipeline

    try:
        config, stages, warnings = core_pipeline.check_config(
            args.config, args.ms, args.stage, all_stages=args.all
        )
        for text in warnings:
            print(f"snel config check: warning: {text}", file=sys.stderr)
    except (core_config.ConfigError, core_pipeline.Refused, OSError) as exc:
        print(f"snel config check: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    print(f"{args.config}: valid for {', '.join(stages)}")
    return config


def _listobs_command(argv):
    """`snel listobs MS`: read-only, so no receipt (as `config`)."""
    parser = argparse.ArgumentParser(
        prog="snel listobs",
        description="Summarise a Measurement Set as CASA's listobs does "
        "(research/v8a-listobs.md). Reads only; writes nothing to the MS.",
    )
    parser.add_argument("ms", help="the Measurement Set")
    parser.add_argument(
        "--json", action="store_true", help="print the record as JSON, not the text"
    )
    parser.add_argument("--listfile", help="write the text (or JSON) to this file")
    parser.add_argument(
        "--overwrite", action="store_true", help="replace an existing --listfile"
    )
    args = parser.parse_args(argv)
    from . import listobs

    try:
        record = listobs.summary(args.ms)
    except (listobs.ListobsError, OSError) as exc:
        print(f"snel listobs: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    out = (
        json.dumps(record, indent=1) + "\n"
        if args.json
        else listobs.text(record, args.ms)
    )
    if args.listfile:
        path = Path(args.listfile)
        if path.exists() and not args.overwrite:
            print(
                f"snel listobs: {path} exists (--overwrite replaces it)",
                file=sys.stderr,
            )
            raise SystemExit(2)
        path.write_text(out, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(out)
    return record


def _mask_command(argv):
    """`snel mask IMAGE`: breizorro's mask of a restored image, or an
    existing mask edited (`snel.mask`, research/breizorro-mask.md), with
    breizorro's option names. Prints the record as JSON."""
    parser = argparse.ArgumentParser(
        prog="snel mask",
        description="A clean mask from a restored FITS image: the pixels above "
        "--threshold times a local noise map, as breizorro 0.2.0 makes it (the "
        "same pixels), then breizorro's steps in its order: merge, subtract, "
        "islands, minimum size, binary, invert, dilate, erode, fill holes. Or, "
        "with --mask-image, the same steps on an existing mask. Region files, "
        "the catalogue, the GUI and --sum-peak are not ported "
        "(research/breizorro-mask.md).",
    )
    parser.add_argument("image", nargs="?", help="the restored image (FITS)")
    parser.add_argument("-r", "--restored-image", help="the same, breizorro's spelling")
    parser.add_argument("-m", "--mask-image", help="an existing mask to edit instead")
    parser.add_argument("-o", "--outfile", help="the mask written (default <image>.mask.fits)")  # fmt: skip
    parser.add_argument("-t", "--threshold", type=float, default=6.5, help="sigma threshold (default 6.5)")  # fmt: skip
    parser.add_argument("-b", "--boxsize", type=int, default=50, help="side of the noise map's box in pixels (default 50)")  # fmt: skip
    parser.add_argument("--savenoise", action="store_true", help="also write <image>.noise.fits")  # fmt: skip
    parser.add_argument("--merge", nargs="+", default=[], metavar="MASK", help="FITS masks to add")  # fmt: skip
    parser.add_argument("--subtract", nargs="+", default=[], metavar="MASK", help="FITS masks to take out")  # fmt: skip
    parser.add_argument("--number-islands", action="store_true", help="write island numbers, not ones")  # fmt: skip
    parser.add_argument("--remove-islands", default="", metavar="N|COORD,...", help="islands to drop, by number or RA:DEC (20h10m13s:14d15m20s)")  # fmt: skip
    parser.add_argument("--extract-islands", default="", metavar="N|COORD,...", help="the only islands to keep")  # fmt: skip
    parser.add_argument("--minimum-size", type=int, default=0, metavar="N", help="drop islands of fewer than N pixels")  # fmt: skip
    parser.add_argument("--make-binary", action="store_true", help="island numbers back to ones")  # fmt: skip
    parser.add_argument("--invert", action="store_true", help="invert the mask")
    parser.add_argument("--dilate", type=int, default=0, metavar="R", help="grow by a disc of R pixels")  # fmt: skip
    parser.add_argument("--erode", type=int, default=0, metavar="N", help="N iterations of erosion")  # fmt: skip
    parser.add_argument("--fill-holes", action="store_true", help="fill closed holes")
    args = parser.parse_args(argv)
    restored = args.restored_image or args.image
    if (restored is None) == (args.mask_image is None):
        parser.error("give a restored image or --mask-image, not both")
    from . import mask as _mask

    def islands(text):
        return [t for t in text.split(",") if t]

    try:
        record = _mask.mask_file(
            restored,
            args.outfile,
            mask_image=args.mask_image,
            threshold=args.threshold,
            boxsize=args.boxsize,
            savenoise=args.savenoise,
            merge=args.merge,
            subtract=args.subtract,
            number_islands=args.number_islands,
            remove_islands=islands(args.remove_islands),
            extract_islands=islands(args.extract_islands),
            minimum_size=args.minimum_size,
            make_binary=args.make_binary,
            invert=args.invert,
            dilate=args.dilate,
            erode=args.erode,
            fill_holes=args.fill_holes,
        )
    except (ValueError, OSError) as exc:
        print(f"snel mask: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    sys.stdout.write(json.dumps(record, indent=1) + "\n")
    return record


def _flagdata_command(argv):
    """`snel flagdata MS mode=clip key=value ...`: CASA's keyword
    names (`snel.tasks.flagdata`); values are Python literals where they
    parse as one (`clipminmax=[0,50]`, `extendflags=False`), else strings.
    Prints the returned record as JSON."""
    import ast

    parser = argparse.ArgumentParser(
        prog="snel flagdata",
        description="CASA's flagdata on a Measurement Set: modes manual, clip, quack, "
        "shadow, elevation, extend, unflag, summary, with CASA's keyword names "
        "(research/v8b-flagdata.md); tfcrop is refused until it reaches parity "
        "(research/v8-tfcrop.md). Writes FLAG unless mode=summary; the flags found "
        "are saved first as a flag version.",
    )
    parser.add_argument(
        "ms", help="the Measurement Set (or calibration table, for clip)"
    )
    parser.add_argument("keywords", nargs="*", metavar="key=value",
                        help="CASA flagdata keywords, e.g. mode=quack quackinterval=8")  # fmt: skip
    args = parser.parse_args(argv)
    kw = {}
    for item in args.keywords:
        key, sep, value = item.partition("=")
        if not sep or not key:
            parser.error(f"{item!r} is not key=value")
        try:
            kw[key] = ast.literal_eval(value)
        except (ValueError, SyntaxError):
            kw[key] = value
    from . import flagdata as _fd
    from . import tasks

    try:
        record = tasks.flagdata(vis=args.ms, **kw)
    except TypeError as exc:
        print(f"snel flagdata: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    except (tasks.Unsupported, _fd.SelectionError, OSError) as exc:
        print(f"snel flagdata: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    sys.stdout.write(json.dumps(record, indent=1) + "\n")
    return record


@contextlib.contextmanager
def _no_stage_running(ms, state, refuse):
    """Keep the run directory of `ms` locked, so that no stage starts while
    the flags or weights are saved or restored. Refused when a stage is
    running, or when the state file `state` cannot say so (#647). Without a
    run directory there is nothing to lock."""
    from . import core_pipeline

    run = state.parent
    if not run.is_dir():
        yield
        return
    with contextlib.ExitStack() as held:
        try:
            held.enter_context(core_pipeline.hold_run_dir(run))
        except core_pipeline.Refused as exc:
            refuse(f"{exc}: a stage may be running on {ms}")
        except OSError as exc:
            refuse(f"cannot lock {run}, so a stage may start on {ms}: {exc}")
        if state.exists():
            _refuse_while_running(ms, state, refuse)
        yield


def _refuse_while_running(ms, path, refuse):
    """Refuse when a stage of the run recorded in the state file `path` is
    running on `ms`, or when the file cannot say so (#647)."""
    from . import core_pipeline

    try:
        entries = json.loads(path.read_text(encoding="utf-8"))["stages"]
        running = [
            (stage, entry["pid"])
            for stage, entry in entries.items()
            if entry.get("status") == "running" and core_pipeline._alive(entry)
        ]
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        refuse(
            f"cannot tell whether a stage is running on {ms}: {path} cannot be read "
            f"({type(exc).__name__}: {exc}). If none is, move the file aside and try "
            "again; a later snel run then starts from the first stage"
        )
    for stage, pid in running:
        refuse(f"{stage} is running on {ms} in process {pid}")


def _flagversions_command(argv):
    """`snel flagversions MS|STORE list | save NAME | restore NAME |
    delete NAME` (issue #205): CASA's flagmanager on an MS's
    `<ms>.flagversions`, and on an MSv4 store's. `restore` first saves the
    flags it replaces as `snel_restore_<UTC time>` (`--no-backup`: not), so
    a restore can be undone. Refused (exit 2) while a stage of the MS's run
    is running."""
    import datetime

    from . import core_pipeline, core_writeback, msv4_flags
    from .formats import flagversions

    parser = argparse.ArgumentParser(
        prog="snel flagversions",
        description="List, save, restore or delete the flag versions of a "
        "Measurement Set (<ms>.flagversions, as CASA's flagmanager writes them) or "
        "of an MSv4 store (<store>.flagversions, a copy of each partition's flag "
        "variable). restore saves the flags it replaces first, as "
        "snel_restore_<UTC time>, unless --no-backup.",
    )
    parser.add_argument("ms", help="the Measurement Set or MSv4 store")
    parser.add_argument("mode", choices=("list", "save", "restore", "delete"))
    parser.add_argument("name", nargs="?", help="the version (save, restore, delete)")
    parser.add_argument("--comment", default="", help="save: the version's comment")
    parser.add_argument("--json", action="store_true", help="list: as JSON")
    parser.add_argument(
        "--no-backup",
        action="store_true",
        help="restore: do not save the current flags first",
    )
    args = parser.parse_args(argv)
    if args.mode != "list" and not args.name:
        parser.error(f"{args.mode} needs a version NAME")
    ms = Path(args.ms)

    def refuse(text, code=2):
        print(f"snel flagversions: {text}", file=sys.stderr)
        raise SystemExit(code)

    if not ms.exists():
        refuse(f"{ms} does not exist")
    store = core_pipeline.is_store(ms)
    tool = msv4_flags if store else flagversions
    if args.mode == "list":
        rows = [{"name": n, "comment": c} for n, c in tool.versions(ms)]
        if args.json:
            sys.stdout.write(json.dumps(rows, indent=1) + "\n")
        elif not rows:
            print(f"{ms}: no flag versions")
        else:
            width = max(len(r["name"]) for r in rows)
            for r in rows:
                print(f"{r['name']:{width}s}  {r['comment']}".rstrip())
        return rows
    state = core_pipeline.default_run_dir(ms) / "state.json"
    guard = (
        contextlib.nullcontext()
        if args.mode == "delete"
        else _no_stage_running(ms, state, refuse)
    )
    try:
        with guard:
            if args.mode == "save":
                tool.save(ms, args.name, comment=args.comment)
                print(f"saved {args.name}")
            elif args.mode == "delete":
                tool.delete(ms, args.name)
                print(f"deleted {args.name}")
            else:
                if not tool.exists(ms, args.name):
                    refuse(f"flag version {args.name!r} of {ms} does not exist")
                if not args.no_backup:
                    when = datetime.datetime.now(datetime.timezone.utc)
                    backup = f"snel_restore_{when:%Y%m%dT%H%M%SZ}"
                    tool.save(ms, backup, comment=f"before restoring {args.name}")
                    print(f"saved the current flags as {backup}")
                if store:
                    msv4_flags.restore_flags(ms, args.name)
                else:
                    core_writeback.restore_flags(ms, args.name)
                print(f"restored {args.name}")
                if state.exists():
                    print(
                        "snel flagversions: note: the run directory "
                        f"{state.parent} still records its stages as they were; "
                        "rerun a stage with --force to redo it from these flags",
                        file=sys.stderr,
                    )
    except ValueError as exc:
        refuse(str(exc))
    except OSError as exc:
        refuse(str(exc), code=1)
    return None


def _weightversions_command(argv):
    """`snel weightversions MS list | restore [NAME]` (issue #536,
    research/weights-keep-536.md): the weight versions snelkat saved before it
    first changed WEIGHT, SIGMA, WEIGHT_SPECTRUM or SIGMA_SPECTRUM
    (`snel_original`). `restore` first saves the weights it replaces as
    `snel_restore_<UTC time>` (`--no-backup`: not). Refused (exit 2) while a
    stage of the MS's run is running."""
    import datetime

    from . import core_ms, core_pipeline, core_writeback
    from .formats import weightversions

    parser = argparse.ArgumentParser(
        prog="snel weightversions",
        description="List or restore the weight versions of a Measurement Set "
        "(<ms>.flagversions/weights.<name>): the WEIGHT, SIGMA, WEIGHT_SPECTRUM and "
        "SIGMA_SPECTRUM columns saved before snelkat first changed them "
        "(snel_original; apply with calwt, apply.reweight, data.write_weights). "
        "restore saves the weights it replaces first, as snel_restore_<UTC time>, "
        "unless --no-backup.",
    )
    parser.add_argument("ms", help="the Measurement Set")
    parser.add_argument("mode", choices=("list", "restore"))
    parser.add_argument(
        "name",
        nargs="?",
        default=core_writeback.DEFAULT_BACKUP,
        help=f"restore: the version (default {core_writeback.DEFAULT_BACKUP})",
    )
    parser.add_argument("--json", action="store_true", help="list: as JSON")
    parser.add_argument(
        "--no-backup",
        action="store_true",
        help="restore: do not save the current weights first",
    )
    args = parser.parse_args(argv)
    ms = Path(args.ms)

    def refuse(text, code=2):
        print(f"snel weightversions: {text}", file=sys.stderr)
        raise SystemExit(code)

    if not ms.exists():
        refuse(f"{ms} does not exist")
    if core_pipeline.is_store(ms):
        refuse(f"{ms} is an MSv4 store; snelkat does not write a store's weights")
    if args.mode == "list":
        rows = [
            {"name": n, "columns": weightversions.columns(ms, n)}
            for n in weightversions.versions(ms)
        ]
        if args.json:
            sys.stdout.write(json.dumps(rows, indent=1) + "\n")
        elif not rows:
            print(f"{ms}: no weight versions")
        else:
            width = max(len(r["name"]) for r in rows)
            for r in rows:
                print(f"{r['name']:{width}s}  {' '.join(r['columns'])}")
        return rows
    state = core_pipeline.default_run_dir(ms) / "state.json"
    try:
        with _no_stage_running(ms, state, refuse):
            if not weightversions.exists(ms, args.name):
                refuse(f"weight version {args.name!r} of {ms} does not exist")
            if not args.no_backup:
                when = datetime.datetime.now(datetime.timezone.utc)
                backup = f"snel_restore_{when:%Y%m%dT%H%M%SZ}"
                with core_ms.open_table(ms, partial=True) as t:
                    names = [c for c in weightversions.COLUMNS if c in dict(t.columns)]
                    weightversions.save(ms, backup, t.getcol, names, t.nrows)
                print(f"saved the current weights as {backup}")
            done = core_writeback.restore_weights(ms, args.name)
            print(f"restored {args.name} ({', '.join(done['columns'])})")
            if done["spread"]:
                print(
                    f"snel weightversions: note: {', '.join(done['spread'])} "
                    "was added by snelkat after the save; it now holds the restored row "
                    "weights repeated over channels",
                    file=sys.stderr,
                )
            if state.exists():
                print(
                    "snel weightversions: note: the run directory "
                    f"{state.parent} still records its stages as they were; rerun a "
                    "stage with --force to redo it from these weights",
                    file=sys.stderr,
                )
    except ValueError as exc:
        refuse(str(exc))
    except OSError as exc:
        refuse(str(exc), code=1)
    return None


def _scale_arcsec(text):
    """`4`, `4asec`, `0.1amin` or `0.001deg` as arcseconds."""
    from . import lightcurve as lc

    number, factor = text, 1.0
    for suffix, f in (("asec", 1.0), ("amin", 60.0), ("deg", 3600.0)):
        if text.endswith(suffix):
            number, factor = text[: -len(suffix)], f
            break
    try:
        value = float(number) * factor
    except ValueError:
        raise lc.LightcurveError(
            f"--scale {text!r}: a number with asec, amin or deg (or none, arcseconds)"
        ) from None
    if not (value > 0 and value < float("inf")):
        raise lc.LightcurveError(f"--scale {text!r} must be positive")
    return value


def _lightcurve_command(argv, options, pinned):
    """`snel lightcurve MS --position NAME=RA,DEC ... --out DIR`
    (task TS-P1, research/ts-p1.md): reads the MS only; writes DIR and a
    receipt beside it."""
    parser = argparse.ArgumentParser(
        prog="snel lightcurve",
        description="Light curves at given positions from the residual (data column "
        "minus MODEL_DATA) of a field after snel run, one point per interval of "
        "--interval-steps integrations: the exact DFT flux at each position, the "
        "nearest pixel of the interval's dirty snapshot image and the image's "
        "robust rms (research/ts-p1.md). Stokes I, natural weighting, linear feeds. "
        "Reads the MS only; writes DIR/lightcurve.csv and DIR/lightcurve.json (strict "
        "JSON: null where a value is not a finite number, such as the flux of a fully "
        "flagged interval). One data description: an MS whose field has rows on "
        "another DATA_DESC_ID than 0 is refused.",
    )
    parser.add_argument("ms", help="the Measurement Set")
    parser.add_argument(
        "--position",
        action="append",
        default=[],
        metavar="[NAME=]RA,DEC",
        help="a position, degrees or hh:mm:ss,dd:mm:ss (repeatable)",
    )
    parser.add_argument(
        "--positions",
        metavar="CSV",
        help="positions from a file with columns name, ra_deg, dec_deg",
    )
    parser.add_argument("--out", required=True, help="the output directory (new)")
    parser.add_argument(
        "--field",
        default="0",
        help="field id or name (default 0); as CASA, digits are an id first "
        'and a name only when no such id exists; "NAME" in double quotes is '
        "a name only",
    )
    parser.add_argument(
        "--column", help="data column (default CORRECTED_DATA if present, else DATA)"
    )
    parser.add_argument(
        "--model-column", default="MODEL_DATA", help="subtracted (default MODEL_DATA)"
    )
    parser.add_argument(
        "--no-model", action="store_true", help="use the data column as it is"
    )
    parser.add_argument(
        "--allow-stale-model",
        action="store_true",
        help="subtract MODEL_DATA although the run directory shows it was not "
        "written by the last image (recorded in lightcurve.json)",
    )
    parser.add_argument(
        "--interval-steps",
        type=int,
        default=1,
        help="integrations per interval (default 1)",
    )
    parser.add_argument(
        "--size", type=int, default=1024, help="snapshot width and height (1024)"
    )
    parser.add_argument(
        "--scale", default="4asec", help="snapshot pixel size (default 4asec)"
    )
    parser.add_argument(
        "--no-images", action="store_true", help="DFT fluxes only, no snapshots"
    )
    parser.add_argument(
        "--fits", action="store_true", help="also write each snapshot as FITS"
    )
    parser.add_argument(
        "--candidates",
        type=float,
        metavar="SIGMA",
        help="also list each snapshot's local maxima at or above SIGMA times its "
        "robust rms, and those of the negated image, in DIR/candidates.csv",
    )
    parser.add_argument(
        "--gridder",
        choices=("wgrid", "wstack"),
        default="wgrid",
        help="snapshot gridder: the exact wgridder (default) or w-stacking, which "
        "at its defaults is off by about 2 %% of the peak at the image edges and "
        "0.1 %% in the inner half against wgrid, as WSClean's w-stacking is "
        "(issue #217; --wstack-kernel 15 --wstack-padding 2 brings the edges to "
        "about 0.2 %%)",
    )
    parser.add_argument(
        "--wstack-layers",
        type=int,
        metavar="N",
        help="w layers of the wstack gridder (default 64)",
    )
    parser.add_argument(
        "--wstack-kernel",
        type=int,
        metavar="K",
        help="gridding kernel size of the wstack gridder, odd (default 7)",
    )
    parser.add_argument(
        "--wstack-padding",
        type=float,
        metavar="P",
        help="grid padding of the wstack gridder (default 1.2; raised to the "
        "next size the GPU FFT takes)",
    )
    parser.add_argument(
        "--device",
        choices=("cpu", "gpu"),
        default="cpu",
        help="device of the wstack gridder (gpu needs the gpu build)",
    )
    parser.add_argument(
        "--channels-out",
        type=int,
        metavar="M",
        help="also a dynamic spectrum: the DFT flux per interval in M equal groups "
        "of contiguous channels (M must divide the channels; WSClean's "
        "-channels-out grouping), in DIR/dynspec.csv (research/ts-p2.md)",
    )
    parser.add_argument(
        "--weights",
        choices=("ms", "unit"),
        default="unit",
        help="visibility weights: unit (the default), every correlation 1 with "
        "flags still applied, as gemclean -unit-weights; or ms, the MS's "
        "WEIGHT_SPECTRUM (else WEIGHT), the default before 0.5.0, which "
        "reproduces earlier light curves (research/ts-p3.md, ts-p4.md)",
    )
    parser.add_argument(
        "--stokes",
        choices=("I", "V"),
        default="I",
        help="the Stokes parameter of every output: I (the default), or V, "
        "WSClean's -pol V for linear feeds, -i (XY - YX)/2 with weight "
        "min(4 w_XY, 4 w_YX) (research/ts-v-62.md)",
    )
    args = parser.parse_args(argv)
    from . import core_grid
    from . import lightcurve as lc

    out = Path(args.out)
    if out.exists():
        print(f"snel lightcurve: {out} exists", file=sys.stderr)
        raise SystemExit(2)
    receipt = Receipt(
        ["snel", "lightcurve", *argv],
        "lightcurve",
        None,
        [args.ms, args.positions, str(out)],
        pinned,
    )

    def finish(code):
        if options["no_receipt"]:
            return
        receipt.write(options["receipt"] or default_receipt(out, "lightcurve"), code)

    try:
        positions = [lc.parse_position(p, k) for k, p in enumerate(args.position)]
        if args.positions:
            import csv

            with open(args.positions, encoding="utf-8", newline="") as f:
                reader = csv.DictReader(f)
                missing = [
                    c
                    for c in ("name", "ra_deg", "dec_deg")
                    if c not in (reader.fieldnames or [])
                ]
                if missing:
                    raise lc.LightcurveError(
                        f"--positions {args.positions}: no column {', '.join(missing)} "
                        "(the header must name name, ra_deg, dec_deg)"
                    )
                for line, row in enumerate(reader, start=2):
                    try:
                        ra, dec = float(row["ra_deg"]), float(row["dec_deg"])
                    except (TypeError, ValueError):
                        raise lc.LightcurveError(
                            f"--positions {args.positions} line {line}: ra_deg and "
                            "dec_deg must be numbers"
                        ) from None
                    if not -90.0 <= dec <= 90.0:
                        raise lc.LightcurveError(
                            f"--positions {args.positions} line {line}: Dec outside "
                            "[-90, 90] degrees"
                        )
                    positions.append((row["name"], ra, dec))
        if args.no_images and (args.fits or args.candidates is not None):
            raise lc.LightcurveError(
                "--fits and --candidates need the snapshots (drop --no-images)"
            )
        if args.device == "gpu" and args.gridder != "wstack":
            raise lc.LightcurveError("--device gpu needs --gridder wstack")
        given = {
            "layers": args.wstack_layers,
            "kernel": args.wstack_kernel,
            "padding": args.wstack_padding,
        }
        if args.gridder != "wstack" and any(v is not None for v in given.values()):
            raise lc.LightcurveError("--wstack-* options need --gridder wstack")
        size, scale = args.size, _scale_arcsec(args.scale)
        if size < 2 or size % 2:
            raise lc.LightcurveError("--size must be an even number of pixels")
        on_snapshot = None
        if args.fits:
            (out / "snapshots").mkdir(parents=True)

            def on_snapshot(k, image, header):
                core_grid.write_fits(
                    out / "snapshots" / f"snapshot-t{k:04d}-dirty.fits", image, header
                )

        result = lc.light_curves(
            args.ms,
            positions,
            field=args.field,
            column=args.column,
            model_column=None if args.no_model else args.model_column,
            interval_steps=args.interval_steps,
            size=size,
            scale_arcsec=scale,
            images=not args.no_images,
            on_snapshot=on_snapshot,
            log=lambda text: print(f"snel lightcurve: {text}", file=sys.stderr),
            gridder=args.gridder,
            device=args.device,
            wstack=given if args.gridder == "wstack" else None,
            candidate_sigma=args.candidates,
            channels_out=args.channels_out,
            weights=args.weights,
            polarization=args.stokes,
            allow_stale_model=args.allow_stale_model,
        )
        lc.write_outputs(result, out)
    except (lc.LightcurveError, OSError, KeyError) as exc:
        finish(2)
        print(f"snel lightcurve: refused\n{exc}", file=sys.stderr)
        raise SystemExit(2) from None
    except BaseException as exc:
        finish(f"exception: {type(exc).__name__}")
        raise
    finish(0)
    print(
        json.dumps(
            {
                "out": out.as_posix(),
                "intervals": result["intervals"],
                "positions": len(positions),
                "seconds": result["seconds"]["total"],
            }
        )
    )
    return result


def dispatch(argv=None):
    """Run one command line; return what the command returned (a stage
    function's summary or record, a comparator's verdict, a run's state)."""
    argv = list(sys.argv[1:] if argv is None else argv)
    options = _global_options(argv)
    if options["version"]:
        from . import __version__

        print(f"snel {__version__}")
        return None
    # Before NumPy: nothing above imports it.
    pinned = pin_threads() if options["pin"] else []
    if not argv or argv[0] in ("-h", "--help"):
        print(usage())
        return None
    if argv[0] == "check":
        return _check(argv[1:], options, pinned)
    if argv[0] == "formats":
        from .formats import cli as formats_cli

        return formats_cli.main(argv[1:])
    if argv[0] in USER_COMMANDS:
        return _pipeline(argv, options, pinned)
    if argv[0] == "config":
        return _config_command(argv[1:])
    if argv[0] == "example":
        from . import example

        return example.main(argv[1:])
    if argv[0] == "listobs":
        return _listobs_command(argv[1:])
    if argv[0] == "split":
        from . import split

        return split.main(argv[1:])
    if argv[0] == "ingest":
        from . import ingest

        return ingest.main(argv[1:])
    if argv[0] == "sdp-cal":
        from . import sdp_cal

        return sdp_cal.main(argv[1:])
    if argv[0] == "flagdata":
        return _flagdata_command(argv[1:])
    if argv[0] == "flagversions":
        return _flagversions_command(argv[1:])
    if argv[0] == "weightversions":
        return _weightversions_command(argv[1:])
    if argv[0] == "mask":
        return _mask_command(argv[1:])
    if argv[0] in ("pbcor", "mosaic"):  # issue #168
        from . import mosaic

        return (mosaic.pbcor_main if argv[0] == "pbcor" else mosaic.mosaic_main)(
            argv[1:]
        )
    if argv[0] == "line":
        from . import line

        return line.main(argv[1:])
    if argv[0] == "lightcurve":
        return _lightcurve_command(argv[1:], options, pinned)
    if argv[0] == "mcp":
        from . import mcp_server

        return mcp_server.main(argv[1:])
    if argv[0] == "watch":
        from . import watch

        return watch.main(argv[1:])
    if argv[0] == "report":
        from . import report

        return report.main(argv[1:])
    if argv[0] == "replay":
        from . import replay

        return replay.main(argv[1:])
    if argv[0] == "qa":
        from . import qa

        return qa.main(argv[1:], options, pinned)
    if argv[0] == "stability":
        from . import stability

        return stability.main(argv[1:])
    if argv[0] == "polfromgain":
        from . import cal_pol

        return cal_pol.polfromgain_main(argv[1:])
    if argv[0] == "spool":
        from . import core_launch

        return core_launch.main(argv[1:])
    if argv[0] == "dask":
        from . import core_dask

        return core_dask.main(argv[1:])
    if argv[0] == "research":
        return _research(argv[1:], options, pinned)
    if argv[0] in STAGES or argv[0] in RESEARCH_TOP_LEVEL:
        print(
            f"snel: {argv[0]} is a research stage now: snel research {' '.join(argv)}",
            file=sys.stderr,
        )
        raise SystemExit(2)
    _usage_error(f"unknown command {argv[0]!r}")


def _research(argv, options, pinned):
    """`snel research ...`: the stage table, as `snelkat ...` was
    before task W2."""
    if not argv or argv[0] in ("-h", "--help"):
        print(research_usage())
        return None
    if argv[0] == "compare":
        return _legacy_compare(argv[1:], options, pinned)
    command = ["snel", "research", *argv]
    if argv[0] == "environment":
        args = _parse("snel research environment", _configure_environment, argv[1:])
        receipt = Receipt(command, "environment", None, [args["run_dir"]], pinned)
        return _call(
            options,
            receipt,
            args["run_dir"],
            "environment",
            COMMANDS["environment"],
            args,
        )
    argv = _legacy(argv)
    stage = argv[0]
    if stage not in STAGES:
        print(f"snel: unknown stage {stage!r}\n\n{research_usage()}", file=sys.stderr)
        raise SystemExit(2)
    if len(argv) == 1 or argv[1] in ("-h", "--help"):
        print(stage_usage(stage))
        if len(argv) == 1:
            raise SystemExit(2)
        return None
    verb, rest = argv[1], argv[2:]
    if verb == "help" or verb not in STAGES[stage]:
        raise SystemExit(f"snel: {stage} has no verb {verb!r}\n\n{stage_usage(stage)}")
    spec = STAGES[stage][verb]
    prog = f"snel research {stage} {verb}"
    if spec["kind"] == "function":
        args = _parse(prog, spec["configure"], rest)
        key = "trend-mirror" if verb == "mirror" else stage
        function = COMMANDS.get(key, spec["function"])
        primary = next(iter(args.values()))
        paths = [v for v in args.values() if isinstance(v, str)]
        receipt = Receipt(command, stage, verb, paths, pinned)
        return _call(options, receipt, primary, verb, function, args)
    if spec["kind"] == "archive":
        args = _parse(prog, spec["configure"], rest)
        paths = [args["run_dir"], args["out"], *args["comparisons"]]
        receipt = Receipt(command, stage, verb, paths, pinned)
        return _call(
            options, receipt, args["out"], verb, archive, {"stage": stage, **args}
        )
    try:
        primary = spec["primary"](rest)
    except IndexError:
        primary = None
    receipt = Receipt(command, stage, verb, rest, pinned)
    try:
        if spec["kind"] == "engine":
            from . import core_compare

            verdict = core_compare.run(spec["name"], rest)
            code = verdict["exit"]
        else:
            code = _run_script(spec["script"], rest)
            judged = verb in ("compare", "precondition")
            verdict = {"exit": code, "passed": code == 0} if judged else None
    except SystemExit as exc:
        _finish(options, receipt, primary, verb, exc.code)
        raise
    except BaseException as exc:
        _finish(options, receipt, primary, verb, f"exception: {type(exc).__name__}")
        raise
    _finish(options, receipt, primary, verb, code, verdict)
    if code:
        raise SystemExit(code)
    return verdict


if __name__ == "__main__":
    sys.exit(main())
