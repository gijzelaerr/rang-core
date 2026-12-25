# SPDX-License-Identifier: MIT
"""The tools of `snel mcp` without the MCP SDK (research/mcp-server.md).

    from snel.mcp_tools import Tools
    tools = Tools(roots=["/data"], allow_write=False)
    tools.listobs("/data/my.ms")
    tools.config_check("config.yaml", "/data/my.ms")

Every tool takes plain arguments and returns a JSON-safe dict; `snel.mcp_server`
registers them on an MCP server. Read tools create and change no file. The
write tools (`run`, `gemclean`) exist only with `allow_write`, take two calls
(the first returns a plan and a single-use token, the second passes it as
`confirm`), save a flag version of the MS before anything writes to it (the
W1 rule), and run the command line as a detached subprocess whose output
goes to a log, never to this process's stdout (the MCP channel).

`python -m snel.mcp_tools --job JOBFILE` is the job runner the write tools
start: it runs the job's argv, then records its exit code in JOBFILE.
"""

import functools
import hashlib
import json
import math
import os
import secrets
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from . import legacy

JOB_SCHEMA = "snel.mcp-job"
TOKEN_SECONDS = 15 * 60
MAX_WAIT = 600
MAX_CARDS = 2000
MAX_LOG = 64 * 1024
MAX_RECEIPTS = 200
STAGES = ("flag", "calibrate", "apply", "image", "selfcal")
STORE_WRITES = frozenset({"flag", "apply"})

# gemclean options the MCP tool passes on, with the number of values each
# takes (-weight briggs takes two, handled below). Anything else is refused:
# the prototype and audit options, and every option not in gemclean's usage.
# tests/test_mcp_pid_and_options.py keeps this in step with gemclean's usage
# text (issue #472), with the refused options and why.
GEMCLEAN_OPTIONS = {
    **dict.fromkeys(
        (
            "-minor-to-threshold",
            "-fast-subminor",
            "-no-fast-subminor",
            "-unit-weights",
            "-no-wgridding",
            "-single",
            "-double",
            "-no-plan-reuse",
            "-beam-no-w",
            "-beam-band",
            "-eager-tiles",
            "-no-restore",
            "-memory-report",
            "-update-model-required",
            "-no-update-model-required",
            "-predict",
            "-join-channels",
            "-mf-weighting",
            "-no-mf-weighting",
            "-join-polarizations",
            "-multiscale",
            "-multiscale-fourier-resync",
            "-no-multiscale-fourier-resync",
            "-multiscale-single",
            "-multiscale-double",
            "-fits-mask-scales",
            "-radler-residual",
            "-fits-mask-after-auto",
            "-save-masks",
            "-reorder",
            "-no-reorder",
            "-no-negative",
        ),
        0,
    ),
    **dict.fromkeys(
        (
            "-scale",
            "-niter",
            "-gain",
            "-mgain",
            "-mgain-misfit",
            "-no-negative-from-scale",
            "-stale-rule",
            "-stale-floor",
            "-stop-tolerance",
            "-stop-rule",
            "-stop-rule-kappa",
            "-stop-rule-samples",
            "-stop-rule-bound",
            "-nmiter",
            "-threshold",
            "-abs-threshold",
            "-auto-threshold",
            "-patch",
            "-theta",
            "-drift",
            "-tau-min",
            "-resync-every",
            "-data-column",
            "-field",
            "-scans",
            "-j",
            "-wgridder-accuracy",
            "-bitpix",
            "-tile",
            "-model-column",
            "-start-model",
            "-channels-out",
            "-fit-spectral-pol",
            "-average-channels",
            "-pol",
            "-multiscale-scales",
            "-multiscale-max-scales",
            "-multiscale-scale-bias",
            "-multiscale-shape",
            "-minor-psf",
            "-multiscale-gain",
            "-taper-gaussian",
            "-taper-tukey",
            "-taper-inner-tukey",
            "-taper-edge",
            "-taper-edge-tukey",
            "-minuv-l",
            "-maxuv-l",
            "-minuvw-m",
            "-maxuvw-m",
            "-fits-mask",
            "-auto-mask",
            "-abs-auto-mask",
            "-auto-mask-nmiter",
            "-major-iteration-mode",
            "-temp-dir",
            "-padding",
            "-super-weight",
            "-weighting-rank-filter",
            "-weighting-rank-filter-size",
            "-average-channels-max-loss",
            "-multiscale-cache-gb",
            "-memory-limit",
        ),
        1,
    ),
    "-size": 2,
    "-channel-range": 2,
    "-weight": 1,
}
GEMCLEAN_PATH_OPTIONS = ("-fits-mask", "-temp-dir")


class ToolError(ValueError):
    """A refused tool call: the message is the whole answer to the client."""


def _now():
    return datetime.now(timezone.utc)


def _stamp(t=None):
    return (t or _now()).strftime("%Y%m%dT%H%M%SZ")


def _json_safe(value):
    """NaN and infinities become None; NumPy scalars and arrays plain Python."""
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if hasattr(value, "tolist") and not isinstance(value, (str, bytes)):
        return _json_safe(value.tolist())
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    if isinstance(value, Path):
        return str(value)
    return value


ERROR_ACCESS_DENIED = 5


def _last_error():
    """The last Win32 error of a `_kernel32` call (a function so tests can
    stand in for it)."""
    import ctypes

    return ctypes.get_last_error()


def _pid_alive(pid):
    if not pid:
        return False
    if sys.platform == "win32":
        import ctypes

        kernel = _kernel32()
        handle = kernel.OpenProcess(0x1000, False, int(pid))  # QUERY_LIMITED
        if not handle:
            # Access denied: the process exists but runs elevated, as another
            # user or behind a restricted token; alive, as POSIX treats EPERM
            # (tools/heavy_lock.py since #410). Anything else (87) is gone.
            return _last_error() == ERROR_ACCESS_DENIED
        try:
            code = ctypes.c_ulong()  # DWORD
            if not kernel.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == 259  # STILL_ACTIVE
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


# On Windows a reader holding a job file open makes the writer's os.replace
# onto it fail with PermissionError, and a reader opening it while the replace
# runs fails the same way (issue 30). The poller (`_waited`, `job_log`) and the
# runner touch the same file, so both sides retry for a short while.
_SHARING_RETRY_S = 10.0


def _retry_sharing(call):
    deadline = time.monotonic() + _SHARING_RETRY_S
    delay = 0.001
    while True:
        try:
            return call()
        except PermissionError:
            if os.name != "nt" or time.monotonic() >= deadline:
                raise
            time.sleep(delay)
            delay = min(2 * delay, 0.05)


def _read_text(path):
    """The text of `path`. On Windows the file is opened with FILE_SHARE_DELETE
    as well as read and write sharing, which Python's open() does not ask for:
    a writer's os.replace onto it then succeeds while it is read (the reader
    keeps the old content). In stress runs under CPU and file load
    (2026-12-05), a reader polling with open() starved the writer's 10 s
    retry in 16 of 360 rounds; with this open, in none of 540."""
    if os.name != "nt":
        return Path(path).read_text(encoding="utf-8")
    import ctypes
    import msvcrt
    from ctypes import wintypes

    k32 = _kernel32()
    generic_read, share_all, open_existing, normal = 0x80000000, 0x7, 3, 0x80
    handle = k32.CreateFileW(
        str(path), generic_read, share_all, None, open_existing, normal, None
    )
    if handle in (None, wintypes.HANDLE(-1).value):
        # winerror 2/3 -> FileNotFoundError, 5/32 -> PermissionError
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY)
    except OSError:
        k32.CloseHandle(handle)
        raise
    with open(fd, encoding="utf-8") as fh:
        return fh.read()


@functools.cache
def _kernel32():
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    # `_pid_alive`'s calls: a pointer-sized HANDLE, not ctypes' default
    # 32-bit int (issue #472).
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.GetExitCodeProcess.restype = wintypes.BOOL
    k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    return k32


# On Windows the name of a file being replaced can be missing for a moment
# while its `<name>.tmp` still exists: a reader saw FileNotFoundError for up to
# 0.06 s in stress runs under load (tests/test_mcp_chain.py
# ::test_run_state_survives_a_polling_reader failed so once in a full check,
# 2026-12-05). A reader retries only while that .tmp exists, so a file that is
# really missing raises at once.
_REPLACE_RETRY_S = 2.0


def _is_file(path):
    """Whether `path` is a file, for one that a writer replaces from
    `<name>.tmp` (`core_pipeline._write_json`): state.json, a job file.

    A plain `is_file()` says no during the replace on Windows, and before a
    new run's first state.json lands on any system; `snel watch` then
    called a live run a plain directory (issue #522). While the .tmp exists
    the look is repeated for up to `_REPLACE_RETRY_S`; without one the answer
    is immediate, after one more look in case the replace finished between
    the two. A .tmp left by a writer that died before its first replace costs
    the full wait on every call and then reads as no file."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    deadline = time.monotonic() + _REPLACE_RETRY_S
    delay = 0.001
    while True:
        if path.is_file():
            return True
        if not tmp.exists():
            return path.is_file()
        if time.monotonic() >= deadline:
            return False
        time.sleep(delay)
        delay = min(2 * delay, 0.05)


def _read_json(path):
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    now = time.monotonic()
    sharing_deadline, replace_deadline = now + _SHARING_RETRY_S, now + _REPLACE_RETRY_S
    delay = 0.001
    looked_again = False
    while True:
        try:
            return legacy.modern(json.loads(_read_text(path)))
        except PermissionError:
            if os.name != "nt" or time.monotonic() >= sharing_deadline:
                raise
        except FileNotFoundError:
            if os.name != "nt" or time.monotonic() >= replace_deadline:
                raise
            if not tmp.exists():
                # No .tmp: the file is missing, or the replace finished
                # between the read and this look. One more read tells.
                if looked_again:
                    raise
                looked_again = True
                continue
        looked_again = False
        time.sleep(delay)
        delay = min(2 * delay, 0.05)


def _write_json(path, payload):
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, indent=1) + "\n", encoding="utf-8", newline="\n")
    _retry_sharing(lambda: os.replace(tmp, path))


def _fingerprint(path):
    """Size and modification time of every file at the top of a table (or of
    one file): cheap, and it changes when the MS or configuration does. An
    MSv4 store keeps only metadata at its top, so for a store it is the
    SHA-256 of every file's path, size and modification time (issue 472)."""
    path = Path(path)
    if not path.exists():
        return None
    if path.is_file():
        st = path.stat()
        return [path.name, st.st_size, st.st_mtime_ns]
    if _is_store(path):
        return ["msv4", _store_digest(path)]
    # A file replaced or removed by a running job between the listing and its
    # stat is left out (the receipt walk's race, issue 438); one stat a file.
    entries = []
    for p in path.iterdir():
        if p.name == "table.lock" or not p.is_file():
            continue
        try:
            st = p.stat()
        except FileNotFoundError:
            continue
        entries.append([p.name, st.st_size, st.st_mtime_ns])
    return sorted(entries)


def _is_store(path):
    """`snel.msv4.is_store`: the predicate `snel run` and `gemclean` use."""
    from . import msv4

    return msv4.is_store(path)


def _store_digest(store):
    digest = hashlib.sha256()
    for top, dirs, files in os.walk(store):
        dirs.sort()
        for name in sorted(files):
            p = Path(top, name)
            try:
                st = p.stat()
            except FileNotFoundError:
                continue
            rel = p.relative_to(store).as_posix()
            digest.update(f"{rel}\0{st.st_size}\0{st.st_mtime_ns}\n".encode())
    return digest.hexdigest()


def _package_env():
    """The environment for a child that must import this `snelkat`."""
    env = dict(os.environ)
    package_root = str(Path(__file__).resolve().parents[1])
    env["PYTHONPATH"] = os.pathsep.join(
        [package_root, *filter(None, [env.get("PYTHONPATH")])]
    )
    return env


def job_status(job):
    """A job record with `state`: starting, running, done, failed or lost
    (the runner died without recording an exit code)."""
    job = dict(job)
    if "exit" in job:
        job["state"] = "done" if job["exit"] == 0 else "failed"
    elif _pid_alive(job.get("pid")) or _pid_alive(job.get("runner_pid")):
        job["state"] = "running"
    elif "pid" not in job and _age_seconds(job.get("started_utc")) < 60:
        job["state"] = "starting"
    else:
        job["state"] = "lost"
    return job


def _age_seconds(iso):
    try:
        return (_now() - datetime.fromisoformat(iso)).total_seconds()
    except (TypeError, ValueError):
        return math.inf


class Tools:
    """The MCP tools of one server process.

    `roots`: when given, every path argument must resolve inside one of them.
    `allow_write`: register (and allow) the write tools. Tokens live in this
    object, so a confirmation never outlives the server that issued it."""

    def __init__(self, roots=(), allow_write=False, python=None):
        self.roots = [Path(r).resolve() for r in roots]
        self.allow_write = bool(allow_write)
        self.python = python or sys.executable
        self._secret = secrets.token_bytes(32)
        self._tokens = {}
        self._runners = []

    # -- paths -------------------------------------------------------------

    def _path(self, value, what, must_exist=True):
        if value is None or str(value) == "":
            raise ToolError(f"{what}: no path given")
        path = Path(os.path.expanduser(str(value))).resolve()
        if self.roots and not any(path.is_relative_to(r) for r in self.roots):
            raise ToolError(
                f"{what} {path} is outside the server's roots "
                f"({', '.join(map(str, self.roots))})"
            )
        if must_exist and not path.exists():
            raise ToolError(f"{what} {path} does not exist")
        return path

    def _ms(self, value, store=None):
        """A Measurement Set (`table.dat`), or an MSv4 store
        (`snel.msv4.is_store`, as `snel run` and `gemclean` take one)
        when `store` is None; otherwise `store` is why this tool refuses one."""
        ms = self._path(value, "MS")
        if (ms / "table.dat").is_file():
            return ms
        if _is_store(ms):
            if store is None:
                return ms
            raise ToolError(f"{ms} is an MSv4 store: {store}")
        raise ToolError(
            f"{ms} is not a Measurement Set (no table.dat) nor an MSv4 store "
            "(no zarr.json or .zgroup)"
        )

    # -- read tools --------------------------------------------------------

    def listobs(self, ms, text=False):
        """CASA listobs's record of an MS (snel.listobs, V8a), and its text."""
        from . import listobs

        ms = self._ms(
            ms,
            store="listobs reads Measurement Sets only (snel.listobs needs "
            "table.dat; a store's listobs is not built)",
        )
        try:
            record = listobs.summary(ms)
        except (listobs.ListobsError, OSError) as exc:
            raise ToolError(str(exc)) from None
        out = {"ms": str(ms), "record": _json_safe(record)}
        if text:
            out["text"] = listobs.text(record, ms)
        return out

    def config_defaults(self):
        """Every configuration key with its default and comment, as YAML."""
        from . import core_config

        return {"yaml": core_config.defaults_yaml()}

    def config_check(self, config, ms=None, stages=None, all_stages=False):
        """`snel config check CONFIG [MS] [--stage ...] [--all]`."""
        from . import core_config, core_pipeline

        config = self._path(config, "configuration")
        ms = self._ms(ms) if ms else None
        bad = [s for s in stages or () if s not in STAGES]
        if bad:
            raise ToolError(f"unknown stage {bad[0]!r}; stages are {', '.join(STAGES)}")
        try:
            resolved, checked, warnings = core_pipeline.check_config(
                config, ms, stages, all_stages=all_stages
            )
        except core_config.ConfigError as exc:
            return {
                "valid": False,
                "config": str(config),
                "ms": str(ms) if ms else None,
                "errors": [{"key": k, "text": t} for k, t in exc.errors],
                "refusals": [str(r) for r in exc.refusals] + exc.problems,
                "report": exc.report(),
            }
        except (core_pipeline.Refused, OSError) as exc:
            return {
                "valid": False,
                "config": str(config),
                "ms": str(ms) if ms else None,
                "errors": [],
                "refusals": [str(exc)],
                "report": str(exc),
            }
        return {
            "valid": True,
            "config": str(config),
            "ms": str(ms) if ms else None,
            "stages": checked,
            "warnings": warnings,
            "run_stages": list(resolved["run"]["stages"]),
        }

    def _run_dir(self, run_dir=None, ms=None):
        from . import core_pipeline

        if run_dir:
            return self._path(run_dir, "run directory", must_exist=False)
        if ms:
            return self._path(
                core_pipeline.default_run_dir(self._ms(ms)),
                "run directory",
                must_exist=False,
            )
        raise ToolError("give run_dir or ms")

    def run_status(self, run_dir=None, ms=None):
        """A run directory's state.json, the MS's flag versions and the jobs
        this server (or an earlier one) started there. Creates nothing."""
        from .formats import flagversions

        path = self._run_dir(run_dir, ms)
        out = {"run_dir": str(path), "exists": path.is_dir(), "stages": {}}
        state_path = path / "state.json"
        if _is_file(state_path):
            state = _read_json(state_path)
            out["ms"] = state.get("ms")
            out["created"] = state.get("created")
            out["updated"] = state.get("updated")
            out["stages"] = _json_safe(state.get("stages", {}))
        # The MS is the argument or the one state.json names; either way it
        # passes the same root check as any other path argument.
        named = ms or out.get("ms")
        if named:
            try:
                ms_path = self._ms(named)
            except ToolError as exc:
                if ms:
                    raise
                out["flag_versions"] = None
                out["flag_versions_note"] = str(exc)
            else:
                out["flag_versions"] = [
                    {"name": n, "comment": c} for n, c in flagversions.versions(ms_path)
                ]
        receipts = path / "receipts"
        out["receipts"] = len(legacy.receipts(receipts)) if receipts.is_dir() else 0
        from .core_cli import read_receipt_index

        index = read_receipt_index(path) or {}
        out["current_receipts"] = {  # issue #280: the one receipt per stage
            stage: entry.get("receipt")
            for stage, entry in (index.get("stages") or {}).items()
        }
        jobs = path / "mcp" / "jobs"
        out["jobs"] = (
            [job_status(_read_json(p)) for p in sorted(jobs.glob("*.json"))]
            if jobs.is_dir()
            else []
        )
        return out

    def receipts(self, path, full=False):
        """The receipts of a run directory (newest last), or one receipt file
        in full."""
        path = self._path(path, "receipt path")
        if path.is_file():
            return {"path": str(path), "receipt": _read_json(path)}
        folder = path / "receipts" if (path / "receipts").is_dir() else path
        files = legacy.receipts(folder)
        out = []
        for p in files[-MAX_RECEIPTS:]:
            try:
                r = _read_json(p)
            except (OSError, ValueError) as exc:
                out.append({"path": str(p), "error": str(exc)})
                continue
            if full:
                out.append({"path": str(p), "receipt": r})
                continue
            out.append(
                {
                    "path": str(p),
                    "command": r.get("command"),
                    "stage": r.get("stage"),
                    "started_utc": r.get("started_utc"),
                    "exit": r.get("exit"),
                    "wall_seconds": (r.get("timings") or {}).get("wall_seconds"),
                    "commit": r.get("commit"),
                    "outputs": len(r.get("outputs") or ()),
                }
            )
        return {"folder": str(folder), "count": len(files), "receipts": out}

    def job_log(self, job, lines=200):
        """The last `lines` lines (at most 64 kB) of a job's log."""
        record = self._job(job)
        # The log path comes from the job file: it is checked like an
        # argument, so a job file cannot point the tool outside the roots.
        log = self._path(record.get("log"), "job log", must_exist=False)
        if not log.is_file():
            return {"job": job_status(record), "log": ""}
        with log.open("rb") as stream:
            stream.seek(0, os.SEEK_END)
            size = stream.tell()
            stream.seek(max(0, size - MAX_LOG))
            text = stream.read().decode("utf-8", "replace")
        tail = text.splitlines()[-max(1, int(lines)) :]
        return {"job": job_status(record), "log": "\n".join(tail), "bytes": size}

    def _job(self, job):
        path = self._path(job, "job file")
        if path.suffix != ".json":
            raise ToolError(f"{path} is not a job file")
        record = _read_json(path)
        if record.get("schema") != JOB_SCHEMA:
            raise ToolError(f"{path} is not a {JOB_SCHEMA} file")
        return record

    def fits_header(self, path, hdu=0):
        """The header cards of one HDU of a FITS file."""
        from astropy.io import fits

        path = self._path(path, "FITS file")
        with fits.open(path, memmap=True, lazy_load_hdus=True) as hdul:
            header = hdul[int(hdu)].header
            cards = [
                {"key": c.keyword, "value": _json_safe(c.value), "comment": c.comment}
                for c in header.cards[:MAX_CARDS]
            ]
            return {
                "path": str(path),
                "hdu": int(hdu),
                "hdus": len(hdul),
                "cards": cards,
                "truncated": len(header.cards) > MAX_CARDS,
            }

    def fits_stats(self, path, hdu=0, plane=None):
        """Statistics of the finite pixels of one HDU (or one plane of it:
        the index into the axes before the last two, flattened)."""
        import numpy as np
        from astropy.io import fits

        path = self._path(path, "FITS file")
        with fits.open(path, memmap=True) as hdul:
            item = hdul[int(hdu)]
            if item.data is None:
                raise ToolError(f"HDU {hdu} of {path} has no data")
            data = np.asarray(item.data)
            shape = list(data.shape)
            if plane is not None:
                planes = data.reshape((-1,) + data.shape[-2:])
                if not 0 <= int(plane) < planes.shape[0]:
                    raise ToolError(f"plane {plane}: the HDU has {planes.shape[0]}")
                data = planes[int(plane)]
            elif data.ndim > 2 and int(np.prod(data.shape[:-2])) == 1:
                data = data.reshape(data.shape[-2:])
            finite = np.isfinite(data)
            values = data[finite].astype(np.float64)
            out = {
                "path": str(path),
                "hdu": int(hdu),
                "shape": shape,
                "plane": plane,
                "bunit": item.header.get("BUNIT"),
                "pixels": int(data.size),
                "finite": int(values.size),
                "nan": int(np.isnan(data).sum()),
            }
            if values.size:
                at = np.unravel_index(
                    int(np.argmax(np.where(finite, np.abs(data), -np.inf))), data.shape
                )
                out.update(
                    min=float(values.min()),
                    max=float(values.max()),
                    mean=float(values.mean()),
                    std=float(values.std()),
                    rms=float(np.sqrt(np.mean(values**2))),
                    median=float(np.median(values)),
                    peak=float(data[at]),
                    peak_pixel=[int(i) for i in at],
                )
                if data.ndim == 2:
                    out["peak_world"] = self._world(item.header, at)
            return _json_safe(out)

    def qa(
        self, image, catalogues=None, residual=None, sources=None,
        radius_arcsec=10.0, alpha=-0.7, freq_hz=None, matches=False,
    ):  # fmt: skip
        """`snel qa` without its JSON file (issue #394): the image's rms,
        peak and dynamic range, its sources (snelkat's island finder, or a
        PyBDSF list), and per catalogue the matches' offsets and flux
        ratios. `catalogues` maps a survey (racs, nvss, sumss) to a file or a
        list of files; `matches` adds the per-source list."""
        from . import qa as qa_mod

        image = self._path(image, "image")
        cats = []
        for survey, files in (catalogues or {}).items():
            if survey not in qa_mod.SURVEYS:
                raise ToolError(
                    f"catalogue survey {survey!r}: one of {', '.join(qa_mod.SURVEYS)}"
                )
            for f in [files] if isinstance(files, str) else list(files):
                cats.append((survey, self._path(f, f"{survey} catalogue")))
        rec = qa_mod.qa(
            image,
            residual=self._path(residual, "residual image") if residual else None,
            sources=self._path(sources, "source list") if sources else None,
            catalogues=cats, radius_arcsec=float(radius_arcsec), alpha=float(alpha),
            freq_hz=freq_hz,
        )  # fmt: skip
        return _json_safe(rec if matches else qa_mod.summary(rec))

    @staticmethod
    def _world(header, at):
        try:
            from astropy.wcs import WCS

            wcs = WCS(header).celestial
            ra, dec = wcs.wcs_pix2world([[at[1], at[0]]], 0)[0]
            return {"ra_deg": float(ra), "dec_deg": float(dec)}
        except Exception:  # noqa: BLE001 (a header without a celestial WCS)
            return None

    def gemclean_options(self):
        """The gemclean options the `gemclean` tool passes on, each with the
        number of values it takes, and gemclean's own usage text (which also
        lists options this server refuses). Runs `gemclean -h`; writes
        nothing."""
        try:
            done = subprocess.run(
                [self.python, "-m", "snel.gemclean", "-h"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=120,
                check=False,
                env=_package_env(),
            )
            usage = (done.stderr or done.stdout).decode("utf-8", "replace")
        except (OSError, subprocess.TimeoutExpired) as exc:
            usage = f"gemclean -h did not run: {exc}"
        return {
            "allowed": dict(sorted(GEMCLEAN_OPTIONS.items())),
            "notes": [
                "-weight takes one value, or two as `briggs <robust>`",
                "give the image prefix as the tool's `name`, not -name",
                "-model-column must name a column starting with MODEL",
                "the model column is written unless -no-update-model-required",
                "-predict writes the model column and makes no image",
            ],
            "usage": usage[-MAX_LOG:],
        }

    # -- confirmation --------------------------------------------------------

    def _issue(self, tool, payload):
        digest = hashlib.sha256(
            self._secret + json.dumps([tool, payload], sort_keys=True).encode()
        ).hexdigest()
        token = digest[:32]
        self._tokens[token] = (tool, digest, time.monotonic() + TOKEN_SECONDS)
        return token

    def _redeem(self, tool, payload, token):
        entry = self._tokens.get(token)
        if entry is None:
            raise ToolError(
                "unknown or used confirmation token: call again without confirm "
                "for a new plan"
            )
        name, digest, expires = entry
        if name != tool:
            raise ToolError(f"this token confirms {name}, not {tool}")
        if time.monotonic() > expires:
            del self._tokens[token]
            raise ToolError("the confirmation token expired; ask for a new plan")
        now = hashlib.sha256(
            self._secret + json.dumps([tool, payload], sort_keys=True).encode()
        ).hexdigest()
        del self._tokens[token]
        if now != digest:
            raise ToolError(
                "the arguments, configuration or MS changed since the plan; "
                "call again without confirm for a new plan"
            )

    def _require_write(self):
        if not self.allow_write:
            raise ToolError("write tools are off: start the server with --allow-write")

    # -- write tools -------------------------------------------------------

    def run(self, config, ms, run_dir=None, force=(), confirm=None, wait_seconds=0):
        """`snel run CONFIG MS`, in two calls: a plan and a token, then
        the run (a detached job) with that token."""
        from . import core_pipeline
        from .formats import flagversions

        self._require_write()
        config = self._path(config, "configuration")
        ms = self._ms(ms)
        rdir = self._run_dir(run_dir, ms)
        force = list(force or ())
        bad = [s for s in force if s not in (*STAGES, "all")]
        if bad:
            raise ToolError(f"--force {bad[0]}: not a stage")
        payload = {
            "config": str(config),
            "config_sha256": hashlib.sha256(config.read_bytes()).hexdigest(),
            "ms": str(ms),
            "ms_fingerprint": _fingerprint(ms),
            "run_dir": str(rdir),
            "force": force,
        }
        if confirm is None:
            check = self.config_check(config, ms)
            if not check["valid"]:
                return {"plan": None, "refused": check}
            stages = check["stages"]
            store = _is_store(ms)
            # On a store calibrate and image write nothing into it, flag and
            # apply write FLAG (research/msv4-cli.md, msv4-apply.md).
            writes = sorted(
                (STORE_WRITES if store else core_pipeline.WRITES_FLAGS).intersection(
                    stages
                )
            )
            backups = []
            if not flagversions.exists(ms, core_pipeline.ORIGINAL):
                backups.append(core_pipeline.ORIGINAL)
            if writes:
                backups.append(f"snel_<stage>_<UTC time> before each of {writes}")
            plan = {
                "command": [
                    "snel",
                    "run",
                    str(config),
                    str(ms),
                    "--run-dir",
                    str(rdir),
                ]
                + [a for s in force for a in ("--force", s)],
                "stages": stages,
                "msv4_store": store,
                "writes_ms": bool(writes) if store else True,
                "writes_flags_in": writes,
                "flag_versions_saved_first": backups,
                "run_dir": str(rdir),
                "warnings": check["warnings"],
                "state": self.run_status(rdir)["stages"],
            }
            return {
                "plan": plan,
                "confirm": self._issue("run", payload),
                "expires_seconds": TOKEN_SECONDS,
                "note": "nothing was written; call run again with confirm=<token>",
            }
        self._redeem("run", payload, confirm)
        saved = self._backup(ms)
        argv = [self.python, "-m", "snel.core_cli", "run", str(config), str(ms)]
        argv += ["--run-dir", str(rdir)]
        argv += [a for s in force for a in ("--force", s)]
        jobs = rdir / "mcp" / "jobs"
        job = self._start("run", argv, jobs, cwd=config.parent, saved=saved)
        return self._waited(job, wait_seconds)

    def gemclean(self, ms, name, options=(), confirm=None, wait_seconds=0):
        """`gemclean [options] -name NAME MS`, options from an allowlist, in
        two calls like `run`."""
        from . import core_writeback

        self._require_write()
        ms = self._ms(ms)
        prefix = self._path(name, "image prefix", must_exist=False)
        if not prefix.parent.is_dir():
            raise ToolError(f"{prefix.parent} does not exist")
        inside = [p for p in prefix.parents if (p / "table.dat").is_file()]
        if inside:
            raise ToolError(
                f"image prefix {prefix} is inside the table {inside[0]}: "
                "images are not written into a Measurement Set"
            )
        inside = [p for p in prefix.parents if _is_store(p)]
        if inside:
            raise ToolError(
                f"image prefix {prefix} is inside the MSv4 store {inside[0]}: "
                "images are not written into a store"
            )
        options = [str(o) for o in options or ()]
        checked = self._gemclean_options(options)
        writes = self._gemclean_writes(options)
        store = _is_store(ms)
        if store:
            self._gemclean_store(ms, writes)
        payload = {
            "ms": str(ms),
            "ms_fingerprint": _fingerprint(ms),
            "name": str(prefix),
            "options": options,
        }
        argv = [
            self.python,
            "-m",
            "snel.gemclean",
            *checked,
            "-name",
            str(prefix),
            str(ms),
        ]
        if confirm is None:
            from .formats import flagversions

            backups = []
            if writes:
                if not flagversions.exists(ms, core_writeback.DEFAULT_BACKUP):
                    backups.append(core_writeback.DEFAULT_BACKUP)
                backups.append("snel_mcp_gemclean_<UTC time>")
            plan = {
                "command": ["gemclean", *checked, "-name", str(prefix), str(ms)],
                "msv4_store": store,
                "writes_ms": writes,
                "ms_columns": [self._model_column(options)] if writes else [],
                "flag_versions_saved_first": backups,
                "outputs": f"{prefix}-*.fits, {prefix}-report.json",
            }
            return {
                "plan": plan,
                "confirm": self._issue("gemclean", payload),
                "expires_seconds": TOKEN_SECONDS,
                "note": "nothing was written; call gemclean again with confirm=<token>",
            }
        self._redeem("gemclean", payload, confirm)
        saved = []
        if writes:
            saved = self._backup(ms, f"snel_mcp_gemclean_{_stamp()}")
        folder = Path(str(prefix) + ".mcp-jobs")
        job = self._start("gemclean", argv, folder, cwd=prefix.parent, saved=saved)
        return self._waited(job, wait_seconds)

    def _gemclean_options(self, options):
        out, i = [], 0
        while i < len(options):
            opt = options[i]
            if opt in ("-name",):
                raise ToolError("give the prefix as `name`, not -name")
            if opt not in GEMCLEAN_OPTIONS:
                raise ToolError(
                    f"gemclean option {opt!r} is not allowed through MCP "
                    "(research/mcp-server.md, section 4)"
                )
            n = GEMCLEAN_OPTIONS[opt]
            if opt == "-weight" and i + 1 < len(options) and options[i + 1] == "briggs":
                n = 2
            values = options[i + 1 : i + 1 + n]
            if len(values) < n or any(
                v.startswith("-") and not _number(v) for v in values
            ):
                raise ToolError(f"gemclean option {opt} takes {n} value(s)")
            if opt in GEMCLEAN_PATH_OPTIONS:
                values = [str(self._path(values[0], f"{opt} file"))]
            if opt == "-start-model":
                # A prefix of model images, not a file: inside the roots.
                start = self._path(values[0], f"{opt} prefix", must_exist=False)
                values = [str(start)]
            if opt == "-model-column" and not values[0].upper().startswith("MODEL"):
                raise ToolError(
                    f"-model-column {values[0]}: through MCP the model goes into "
                    "a column whose name starts with MODEL (visibility columns "
                    "are not backed up)"
                )
            out += [opt, *values]
            i += 1 + n
        return out

    @staticmethod
    def _gemclean_store(store, writes):
        """gemclean reads a store and writes nothing into it
        (research/msv4-image.md): refused here as gemclean would refuse it."""
        from . import msv4

        if writes:
            raise ToolError(
                f"{store} is an MSv4 store: gemclean reads a store but does not "
                "write one (-predict and the model column update are not built "
                "for a store); pass -no-update-model-required"
            )
        if not msv4.has_msv4():
            raise ToolError(
                f"{store} is an MSv4 store: snel.msv4 needs the extra, "
                "pip install 'snelkat[msv4]' (Python 3.11+)"
            )

    @staticmethod
    def _gemclean_writes(options):
        """True when gemclean will write the MS: -predict, or the model update
        after imaging, which is gemclean's default."""
        if "-predict" in options:
            return True
        update = True
        for opt in options:
            if opt == "-update-model-required":
                update = True
            elif opt == "-no-update-model-required":
                update = False
        return update

    @staticmethod
    def _model_column(options):
        if "-model-column" in options:
            return options[options.index("-model-column") + 1]
        return "MODEL_DATA"

    def _backup(self, ms, extra=None):
        """Save `snel_original` (if missing) and `extra`: the W1 rule. A
        store's flags are saved by `snel.msv4_flags`, as its stages save them."""
        from . import core_writeback, msv4_flags

        writeback = msv4_flags if _is_store(ms) else core_writeback
        saved = []
        if writeback.backup_flags(ms, core_writeback.DEFAULT_BACKUP):
            saved.append(core_writeback.DEFAULT_BACKUP)
        if extra and writeback.backup_flags(ms, extra, comment="before MCP gemclean"):
            saved.append(extra)
        return saved

    def _start(self, tool, argv, folder, cwd, saved):
        folder.mkdir(parents=True, exist_ok=True)
        ident = f"{tool}-{_stamp()}-{secrets.token_hex(3)}"
        job_path = folder / f"{ident}.json"
        log = folder / f"{ident}.log"
        record = {
            "schema": JOB_SCHEMA,
            "version": 1,
            "id": ident,
            "tool": tool,
            "argv": argv,
            "cwd": str(cwd),
            "log": str(log),
            "started_utc": _now().isoformat(timespec="seconds"),
            "flag_versions_saved": saved,
        }
        _write_json(job_path, record)
        kwargs = {}
        if os.name == "nt":
            kwargs["creationflags"] = (
                subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
            )
        else:
            kwargs["start_new_session"] = True
        env = _package_env()
        self._runners.append(
            subprocess.Popen(
                [self.python, "-m", "snel.mcp_tools", "--job", str(job_path)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                cwd=cwd,
                env=env,
                **kwargs,
            )
        )
        return job_path

    def _waited(self, job_path, wait_seconds):
        deadline = time.monotonic() + min(max(0.0, float(wait_seconds or 0)), MAX_WAIT)
        while True:
            for runner in self._runners:
                runner.poll()  # reap finished runners
            record = job_status(_read_json(job_path))
            if record["state"] == "lost":
                # The runner may have written `exit` and quit between the read
                # and the pid checks: read once more before calling it lost.
                record = job_status(_read_json(job_path))
            if record["state"] in ("done", "failed", "lost"):
                break
            if time.monotonic() >= deadline:
                break
            time.sleep(0.25)
        return {"job_file": str(job_path), "job": record}


def _number(text):
    try:
        float(text)
    except ValueError:
        return False
    return True


def run_job(job_path):
    """Run one job file's argv with output to its log; record pid and exit."""
    job_path = Path(job_path)
    record = _read_json(job_path)
    with open(record["log"], "ab") as log:
        try:
            proc = subprocess.Popen(
                record["argv"],
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                cwd=record["cwd"],
            )
        except OSError as exc:
            log.write(f"snel.mcp_tools: cannot start: {exc}\n".encode())
            code = 127
        else:
            record["pid"] = proc.pid
            record["runner_pid"] = os.getpid()
            _write_json(job_path, record)
            code = proc.wait()
    record = _read_json(job_path)
    record["exit"] = code
    record["finished_utc"] = _now().isoformat(timespec="seconds")
    _write_json(job_path, record)
    return code


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--job":
        sys.exit(0 if run_job(sys.argv[2]) == 0 else 1)
    print("usage: python -m snel.mcp_tools --job JOBFILE", file=sys.stderr)
    sys.exit(2)
