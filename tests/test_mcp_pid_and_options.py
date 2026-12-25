"""snel.mcp_tools (issue #472): a job's liveness on Windows and the gemclean
option allowlist against gemclean's usage text.

On Windows `OpenProcess` fails with ERROR_ACCESS_DENIED for a live process
that runs elevated, as another user or behind a restricted token;
`_pid_alive` read that as dead, so `job_status` marked a live job lost (the
fix tools/heavy_lock.py had since #410). Its kernel32 was also untyped, so the
HANDLE came back as a 32-bit int.
"""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from snel import mcp_tools

ROOT = Path(__file__).resolve().parents[1]


class _Kernel32:
    """Stands in for `_kernel32()`: OpenProcess returns `handle`."""

    def __init__(self, handle, exit_code=259):
        self.handle, self.exit_code, self.closed = handle, exit_code, 0

    def OpenProcess(self, access, inherit, pid):
        return self.handle

    def GetExitCodeProcess(self, handle, ref):
        ref._obj.value = self.exit_code
        return 1

    def CloseHandle(self, handle):
        self.closed += 1
        return 1


def _windows(monkeypatch, k32, last_error):
    monkeypatch.setattr(mcp_tools.sys, "platform", "win32")
    monkeypatch.setattr(mcp_tools, "_kernel32", lambda: k32)
    monkeypatch.setattr(mcp_tools, "_last_error", lambda: last_error)


def test_access_denied_is_alive(monkeypatch):
    _windows(monkeypatch, _Kernel32(0), mcp_tools.ERROR_ACCESS_DENIED)
    assert mcp_tools._pid_alive(4242) is True


def test_other_open_failures_are_dead(monkeypatch):
    for code in (87, 0, 6):  # 87, ERROR_INVALID_PARAMETER: no such pid
        _windows(monkeypatch, _Kernel32(0), code)
        assert mcp_tools._pid_alive(4242) is False, code


def test_an_opened_process_is_judged_by_its_exit_code(monkeypatch):
    for code, alive in ((259, True), (0, False)):  # 259: STILL_ACTIVE
        k = _Kernel32(0x7FF6_0000_1234, exit_code=code)  # a 64-bit handle
        _windows(monkeypatch, k, 0)
        assert mcp_tools._pid_alive(4242) is alive and k.closed == 1


def test_pid_alive_on_this_system():
    assert mcp_tools._pid_alive(os.getpid())
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait()
    assert not mcp_tools._pid_alive(gone.pid)
    assert not mcp_tools._pid_alive(None) and not mcp_tools._pid_alive(0)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows handles")
def test_windows_calls_are_typed_and_system_is_alive():
    from ctypes import wintypes

    k = mcp_tools._kernel32()
    assert k.OpenProcess.restype is wintypes.HANDLE
    # pid 4 is the System process: always running, and OpenProcess refuses
    # it with access denied unless the caller is elevated.
    assert mcp_tools._pid_alive(4)


# Options gemclean's usage lists that the MCP tool refuses, and why.
REFUSED = {
    "-name": "the tool's `name` argument gives the prefix",
    "-apply-diagonal-gains": "a pipeline sidecar file, not checked against the roots",
    "-doppler-factors": "a sidecar file, not checked against the roots (#226)",
    "-doppler-grid": "only with -doppler-factors",
    "-doppler-mode": "only with -doppler-factors",
    "-gram-operator": "prototype",
    "-floor-iterations": "audit",
    "-audit": "audit",
    "-simd": "diagnostic",
    "-replay": "development: a dump directory in place of the MS",
    "-replay-dump": "development: writes into a directory not checked",
    "-multiscale-trace": "development: writes a file not checked",
}


def _usage():
    """{option: values it takes} from gemclean's usage text in the source."""
    src = (ROOT / "core" / "src" / "gemclean" / "cli.rs").read_text(encoding="utf-8")
    usage = src.split('const USAGE: &str = "', 1)[1].split('";', 1)[0]
    out = {}
    for line in usage.splitlines():
        m = re.match(r"  (-[a-z][a-z0-9-]*)(?: / (-[a-z][a-z0-9-]*))?(.*)", line)
        if not m:
            continue
        # The values: <name> placeholders, or one literal word (`dual`),
        # before the description (after two spaces, or one when it is prose).
        args = re.split(r"\s{2,}", m[3], maxsplit=1)[0].strip()
        n = len(re.findall(r"<[^>]+>", args)) or (1 if args and " " not in args else 0)
        for opt in filter(None, m.group(1, 2)):
            out[opt] = n
        alias = re.search(r"\(alias (-[a-z][a-z0-9-]*)\)", line)
        if alias:
            out[alias[1]] = n
    return out


def test_gemclean_allowlist_follows_the_usage():
    usage = _usage()
    assert len(usage) > 80, "the usage text was not found"
    allowed = mcp_tools.GEMCLEAN_OPTIONS
    assert not set(allowed) - set(usage), "allowed but not in gemclean's usage"
    assert not set(REFUSED) & set(allowed)
    missing = set(usage) - set(allowed) - set(REFUSED)
    assert not missing, f"in gemclean's usage, neither allowed nor refused: {missing}"
    wrong = {o: (n, usage[o]) for o, n in allowed.items() if usage[o] != n}
    assert not wrong, f"values taken (allowlist, usage): {wrong}"


def test_the_weighting_options_pass():
    opts = [
        "-padding", "1.3",
        "-super-weight", "0.5",
        "-weighting-rank-filter", "3",
        "-weighting-rank-filter-size", "16",
        "-no-negative",
        "-memory-limit", "40",
    ]  # fmt: skip
    assert mcp_tools.Tools()._gemclean_options(opts) == opts


@pytest.mark.parametrize("flag", ["-fast-subminor", "-no-fast-subminor"])
def test_hogbom_options_pass(flag):
    opts = [flag, "-auto-mask-nmiter", "0"]
    assert mcp_tools.Tools()._gemclean_options(opts) == opts
