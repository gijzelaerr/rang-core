# SPDX-License-Identifier: MIT
"""GeMClean's report is the same for two identical runs outside its measured
keys (research/msv4-image.md, the report-determinism finding): on a small
simulated MS, multiscale CLEAN on and the memory estimate written, two runs
give byte-identical FITS and reports equal once the timings, the measured
memory figures and the paths are left out. `memory_estimate.phase` (an
argmax over measured resident memory) is no longer in the report."""

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from rang import core_ms, core_ms_write

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "w1_writeback", ROOT / "examples/w1_writeback.py"
)
w1 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(w1)

NANT, NCHAN, NINT = 8, 8, 12
MEASURED = re.compile(
    r"^\.argv|^\.ms$|seconds|^\.peak_memory_bytes$|"
    r"^\.memory_estimate\.(bytes|gib|inputs\.resident|inputs\.resident_peak|"
    r"phases\[\d+\]\.bytes)$|"
    # The process's measured memory per phase: heap (its peak follows the
    # concurrent allocations of the worker threads), resident and swap (written
    # where the counting allocator runs, as on Linux; null on Windows).
    r"^\.memory\.phases\[\d+\]\.(heap_end_bytes|heap_peak_bytes|rss_bytes|rss_peak_bytes|swap_bytes)$|"
    # The multiscale cache budget: the memory left above the resident memory
    # (research/run-speed.md); it changes how often a convolver is rebuilt only.
    r"^\.multiscale(\[\d+\])?\.cache_bytes$"
)


def _gemclean():
    try:
        from rang import _core
    except ImportError:
        pytest.skip("the extension is not built")
    return _core


def make_ms(path):
    pairs = NANT * (NANT - 1) // 2
    ms = w1.make_ms(path, pairs * NINT, NCHAN, flag="tiled", nant=NANT)
    base = np.array([5109224.0, 2006790.0, -3239100.0])
    with core_ms_write.open_table(ms / "ANTENNA", readonly=False) as t:
        t.addrows(NANT)
        t.putcol("POSITION", base + 150.0 * np.arange(NANT)[:, None] * [1, 0.5, 0.2])
        t.putcol("NAME", [f"m{a:03d}" for a in range(NANT)])
    with core_ms_write.open_table(ms / "FIELD", readonly=False) as t:
        t.addrows(1)
        t.putcol("NAME", ["TGT"])
        t.putcol("PHASE_DIR", np.array([[[0.5, -0.6]]]))
    with core_ms.open_table(ms / "SPECTRAL_WINDOW") as t:
        freq = np.asarray(t.getcol("CHAN_FREQ")[0], float)
    rng = np.random.default_rng(20261130)
    with core_ms_write.open_table(ms, readonly=False) as t:
        n = len(t.getcol("ANTENNA1"))
        uvw = rng.uniform(-400, 400, (n, 3))
        uvw[:, 2] *= 0.05
        t.putcol("UVW", uvw)
        t.putcol("FLAG", np.zeros((n, NCHAN, 4), bool))
        t.putcol("FLAG_ROW", np.zeros(n, bool))
        t.putcol("WEIGHT", np.ones((n, 4), np.float32))
        # Two point sources and a Gaussian blob, plus noise.
        lam = 299_792_458.0 / freq
        u, v = uvw[:, :1] / lam, uvw[:, 1:2] / lam
        vis = (
            2.0
            + 0.8 * np.exp(-2j * np.pi * (u * 3e-3 + v * 1e-3))
            + 1.5
            * np.exp(-2 * (np.pi * 2e-3) ** 2 * (u**2 + v**2))
            * np.exp(-2j * np.pi * (u * -2e-3 + v * 2e-3))
        )
        data = np.zeros((n, NCHAN, 4), complex)
        data[..., 0] = data[..., 3] = vis
        data += 0.05 * (
            rng.standard_normal(data.shape) + 1j * rng.standard_normal(data.shape)
        )
        t.putcol("DATA", data.astype(np.complex64))
    return ms


def _flat(d, p=""):
    out = {}
    if isinstance(d, dict):
        for k, v in d.items():
            out.update(_flat(v, f"{p}.{k}"))
    elif isinstance(d, list):
        for i, v in enumerate(d):
            out.update(_flat(v, f"{p}[{i}]"))
    else:
        out[p] = d
    return out


def _run(ms, out, multiscale=True):
    # Each run in its own process, as the image stage runs it: the report's
    # `memory.buffers` is a process-wide record.
    _gemclean()
    out.mkdir()
    code = subprocess.run(
        [
            sys.executable,
            "-m",
            "rang.gemclean",
            "-name",
            str(out / "img"),
            "-size",
            "128",
            "128",
            "-scale",
            "30asec",
            "-weight",
            "briggs",
            "0",
            "-niter",
            "2000",
            "-mgain",
            "0.8",
            "-auto-threshold",
            "1",
            *(["-multiscale"] if multiscale else []),
            "-j",
            "4",
            "-no-update-model-required",
            "-memory-limit",
            "8",
            str(ms),
        ],
        check=False,
    ).returncode
    assert code == 0
    report = json.loads((out / "img-report.json").read_text(encoding="utf-8"))
    fits = {p.name: p.read_bytes() for p in sorted(out.glob("*.fits"))}
    return report, fits


@pytest.mark.parametrize("multiscale", [True, False])
def test_two_identical_runs_give_the_same_report(tmp_path, multiscale):
    # Multiscale: the reported predicted misfit change; single scale: the
    # memory estimate (written on that path only).
    ms = make_ms(tmp_path / "x.ms")
    ra, fa = _run(ms, tmp_path / "a", multiscale)
    rb, fb = _run(ms, tmp_path / "b", multiscale)
    assert fa == fb and fa
    assert ra["run"]["cycles"], "CLEAN ran no cycle"
    if not multiscale:
        assert ra["memory_estimate"] and "phase" not in ra["memory_estimate"]
    a = {k: v for k, v in _flat(ra).items() if not MEASURED.search(k)}
    b = {k: v for k, v in _flat(rb).items() if not MEASURED.search(k)}
    assert a == b
