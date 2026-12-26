# SPDX-License-Identifier: MIT
"""Issue #56: gemclean writes one progress line per major cycle as the cycle
ends (cycle, peak, threshold, components so far, wall seconds), before the
end-of-run report, and `snel watch` shows the last one."""

import importlib.util
import json
import re
import subprocess
from pathlib import Path

import numpy as np
import pytest
from snel import core_ms_write, core_pipeline, watch

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("g8", HERE / "test_g8_gemclean.py")
g8 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(g8)

LINE = re.compile(
    r"^gemclean cycle (\d+): peak (\S+), threshold (\S+), (\d+) components so far, ([\d.]+) s$"
)


def test_one_line_per_major_cycle_before_the_report(tmp_path):
    ms = g8.tiny_ms(tmp_path / "tiny.ms")
    log = tmp_path / "gemclean.log"
    with log.open("w", encoding="utf-8") as fh:
        done = subprocess.run(
            [str(a) for a in (g8.script(), "-name", tmp_path / "img", *g8.SMALL, ms)],
            stdout=fh,
            stderr=subprocess.STDOUT,
            check=False,
        )
    text = log.read_text(encoding="utf-8", errors="replace").splitlines()
    assert done.returncode == 0, text[-5:]
    # The end-of-run summary the pipeline parses; no progress line matches it.
    stop = [(i, core_pipeline._GEMCLEAN_STOP.search(t)) for i, t in enumerate(text)]
    summary, m = next((i, m) for i, m in stop if m)
    cycles = int(m.group(2))
    assert sum(1 for _, m in stop if m) == 1
    found = [
        (i, LINE.match(t))
        for i, t in enumerate(text)
        if t.startswith("gemclean cycle ")
    ]
    assert len(found) == cycles >= 1
    assert all(m for _, m in found), [text[i] for i, m in found if not m]
    numbers = [int(m.group(1)) for _, m in found]
    assert numbers == list(range(1, cycles + 1))
    comps = [int(m.group(4)) for _, m in found]
    assert comps == sorted(comps)
    # Written as each cycle ends: every progress line comes before the summary.
    assert max(i for i, _ in found) < summary
    # snel watch shows the last one.
    assert watch.last_cycle_line(log) == text[found[-1][0]]


@pytest.mark.parametrize(
    "options, target, reason",
    [
        ("-abs-auto-mask 0.6 -niter 1", 0.01, "Components"),
        ("-abs-auto-mask 0.01 -nmiter 1 -niter 200", 0.01, "MajorCycles"),
        (
            "-abs-auto-mask 0.6 -auto-mask-nmiter 0 -channels-out 2 -join-channels -niter 200",
            0.01,
            "CycleBudget",
        ),
        ("-multiscale -multiscale-scales 0 -niter 1", 0.5, "Components"),
    ],
)
def test_budget_stop_in_report_and_selfcal_summary(tmp_path, options, target, reason):
    ms = g8.tiny_ms(tmp_path / "tiny.ms")
    args = g8.SMALL[: g8.SMALL.index("-niter")]
    done = g8.run(
        [
            g8.script(), "-name", tmp_path / "img", *args, "-mgain", "0.8",
            "-threshold", target, "-no-update-model-required", "-j", "2",
            *options.split(), ms,
        ]
    )  # fmt: skip
    assert done.returncode == 0, done.stdout + done.stderr
    assert "auto-mask: threshold reached" not in done.stdout
    log = tmp_path / "gemclean.log"
    log.write_text(done.stdout, encoding="utf-8")
    run = json.loads((tmp_path / "img-report.json").read_text(encoding="utf-8"))["run"]
    assert run["stop"] == reason
    assert run["residual_peak_abs"] > run["target_threshold"] == target
    keys = (
        "stop",
        "components",
        "major_cycles",
        "residual_peak_abs",
        "target_threshold",
    )
    assert core_pipeline.gemclean_stop(log) == {k: run[k] for k in keys}


@pytest.mark.parametrize(
    "options, group",
    [
        ("-channels-out 2 -join-channels -mgain 1", 0),
        ("-abs-auto-mask 0.001 -mgain 0.99", 0),
        ("-channels-out 4 -mgain 0.99", 1),
    ],
)
def test_multiscale_divergence_is_reported(tmp_path, options, group):
    # #681 in miniature. Move the point off centre and between pixels, and
    # use a deep, high-gain sub-loop to trip the existing peak-growth limit.
    ms = g8.tiny_ms(tmp_path / "tiny.ms")
    separate = "-channels-out" in options and "-join-channels" not in options
    with core_ms_write.open_table(ms / "SPECTRAL_WINDOW") as t:
        freq = t.getcol("CHAN_FREQ")[0]
    with core_ms_write.open_table(ms, readonly=False) as t:
        u, v, w = t.getcol("UVW").T
        x, y = np.deg2rad(np.array([-24.5, 5.6]) * 4 / 3600)
        phase = u * x - v * y - w * (np.sqrt(1 - x * x - y * y) - 1)
        data = t.getcol("DATA")
        # Only the second of four separate groups diverges, so a normal
        # last channel must not hide it in the pipeline summary.
        chans = slice(2, 4) if separate else slice(None)
        vis = np.exp(-2j * np.pi * phase[:, None] * freq[chans] / 299792458)
        data[:, chans, 0] = data[:, chans, 3] = vis
        t.putcol("DATA", data)
    done = g8.run(
        [
            g8.script(), "-name", tmp_path / "img", "-size", 64, 64, "-scale", "4asec",
            "-weight", "briggs", 0, "-gain", 1.9, "-multiscale", "-multiscale-scales", 0,
            "-multiscale-gain", 1, "-threshold", 0.0001, "-niter", 10000, "-nmiter", 3,
            "-no-update-model-required", "-j", 2, *options.split(), ms,
        ]
    )  # fmt: skip
    assert done.returncode == 0, done.stdout + done.stderr
    report = json.loads((tmp_path / "img-report.json").read_text(encoding="utf-8"))
    run = report["channels"][group]["run"] if separate else report["run"]
    cycle = run["cycles"][-1]
    assert "end Diverged" in done.stdout
    assert run["stop"] == cycle["stop"] == "Diverged"
    assert "stop Diverged;" in done.stdout
    warnings = [s for s in (done.stdout + done.stderr).splitlines() if "warning" in s]
    assert len(warnings) == 1
    assert warnings[0] in done.stderr
    match = re.fullmatch(
        rf"warning: gemclean multiscale Diverged in report cycle {cycle['index']}, "
        rf"channel group {group}, Q before (\S+), Q after (\S+)",
        warnings[0],
    )
    assert match and tuple(map(float, match.groups())) == (
        cycle["q_before"],
        cycle["q_after"],
    )
    log = tmp_path / "gemclean.log"
    log.write_text(done.stdout, encoding="utf-8")
    summary = core_pipeline.gemclean_stop(log)
    assert summary["stop"] == "Diverged"
    assert summary["components"] == run["components"]
