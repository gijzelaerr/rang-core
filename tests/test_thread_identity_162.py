# SPDX-License-Identifier: MIT
"""Issues #162 and #125: images and selfcal gain stores are byte-identical
across thread counts, processes and chunking, on A1 small in CI.

The determinism matrix (tools/determinism_matrix.py, issue #390,
research/determinism-matrix.md) measured this by hand on nash and glacier;
these tests run a part of it on every push. Each case makes a base at one
thread and one process up to the stage it checks, then reruns only that
stage from the base's snapshot under the other settings and asserts that
every canonical item (MS columns, CASA tables, gain-store arrays, FITS
pixels and headers without volatile cards) has the same bytes.
"""

import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if not (TOOLS / "determinism_matrix.py").is_file():
    pytest.skip("tools/ is in a checkout, not in the sdist", allow_module_level=True)
sys.path.insert(0, str(TOOLS))
import determinism_matrix as matrix

CASES = {
    # Högbom on one channel, the tutorial's image (#162).
    "image-hogbom": (None, "image", ["t3-p1", "t8-p1"]),
    # Multiscale over two joined channels (#162).
    "image-multiscale-joined": ("multiscale-joined.yaml", "image", ["t3-p1", "t8-p1"]),
    # Sp then Sa, at 4 threads and in chunks over 2 processes (#125).
    "selfcal-sp-sa": ("selfcal-sp-sa.yaml", "selfcal", ["t4-p1", "t4-p2-c480"]),
    # Sd (#125).
    "selfcal-sd": ("selfcal-sd.yaml", "selfcal", ["t4-p1", "t4-p2-c480"]),
}


@pytest.fixture(scope="module")
def a1_small(tmp_path_factory):
    out = tmp_path_factory.mktemp("a1")
    matrix.cmd_generate(out, [matrix.gate.GENERATE_WORKERS])
    return out / matrix.GATE_MS


@pytest.mark.parametrize("case", sorted(CASES))
def test_a_stage_is_identical_across_threads_processes_and_chunks(
    case, a1_small, tmp_path
):
    overlay, stage, labels = CASES[case]
    out = tmp_path / case
    shutil.copytree(a1_small, out / matrix.GATE_MS)
    config = matrix.read_overlay(TOOLS / "determinism" / overlay) if overlay else None
    matrix.cmd_base(out, None, overlay=config, until=stage)
    for label in labels:
        matrix.cmd_run(out, label, [stage])
    matrix.cmd_report(out)
    report = json.loads((out / "matrix.json").read_text(encoding="utf-8"))
    for label in labels:
        result = report["runs"][label][stage]
        assert "refused" not in result, result
        differ = {k: v for k, v in result["items"].items() if not v["identical"]}
        assert result["items"] and not differ, (label, differ)
