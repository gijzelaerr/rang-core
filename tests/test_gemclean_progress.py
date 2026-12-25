# SPDX-License-Identifier: MIT
"""Issue #56: gemclean writes one progress line per major cycle as the cycle
ends (cycle, peak, threshold, components so far, wall seconds), before the
end-of-run report, and `snel watch` shows the last one."""

import importlib.util
import json
import re
import subprocess
from pathlib import Path

import pytest
from snel import core_pipeline, watch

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
