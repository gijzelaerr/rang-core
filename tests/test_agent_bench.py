# SPDX-License-Identifier: MIT
"""The agent benchmark (research/agent-benchmark.md; issue 27, piece 2):
`tools/agent_bench.py` on inputs built inside each test.

For every task: snelkat's scripted reference solution passes the scorer (the
dry run on real outputs), a workspace nobody touched fails, and a
deliberately wrong output fails. No test starts an agent that reaches a
model or a network: the one `run` test's "agent" is a Python one-liner."""

import importlib.util
import json
import os
import sys
from pathlib import Path

import numpy as np
import pytest
from snel import core_ms_write

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "agent_bench", ROOT / "tools" / "agent_bench.py"
)
bench = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bench)

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)

CI_TASKS = [t for t in bench.TASKS if t != "AB-02"]


def _failed(result):
    return [c["check"] for c in result["checks"] if not c["pass"]]


def _rescore(run):
    return bench.score_run(run)


def _answer(run, **changes):
    path = run / "workspace" / bench.ANSWER
    answer = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    answer.update(changes)
    path.write_text(json.dumps(answer), encoding="utf-8")
    return answer


def _scale_column(ms, column, factor):
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol(column, (t.getcol(column) * factor).astype(np.complex64))


def break_ab01(run):
    answer = json.loads((run / "workspace" / bench.ANSWER).read_text(encoding="utf-8"))
    _answer(run, n_channels=answer["n_channels"] + 1)
    return "n_channels"


def break_ab03(run):
    answer = json.loads((run / "workspace" / bench.ANSWER).read_text(encoding="utf-8"))
    _answer(run, runs=not answer["runs"])
    return "runs"


def break_ab04(run):
    ms = run / "workspace" / "obs.ms"
    with core_ms_write.open_table(ms, readonly=False) as t:
        flag = t.getcol("FLAG")
        flag[0, 0, 0] = not flag[0, 0, 0]
        t.putcol("FLAG", flag)
    return "FLAG equals the port's flags, every cell"


def break_ab05(run):
    _scale_column(run / "workspace" / "obs.ms", "MODEL_DATA", 1 + 1e-4)
    return "XX and YY against the direct Fourier sum (relative L2)"


def break_ab06(run):
    answer = json.loads((run / "workspace" / bench.ANSWER).read_text(encoding="utf-8"))
    _answer(run, flux_jy=answer["flux_jy"] * (1 + 1e-4))
    return "the answer's flux against the planted flux (relative)"


def break_ab07(run):
    _scale_column(run / "workspace" / "obs.ms", "CORRECTED_DATA", 1 + 1e-3)
    return "|C - M| / |M| on the calibrator, median"


BREAK = {
    "AB-01": break_ab01,
    "AB-03": break_ab03,
    "AB-04": break_ab04,
    "AB-05": break_ab05,
    "AB-06": break_ab06,
    "AB-07": break_ab07,
}


@pytest.mark.parametrize("task", CI_TASKS)
def test_untouched_fails_reference_passes_wrong_fails(task, tmp_path):
    seed = 1
    untouched = bench.prepare(task, seed, tmp_path / "untouched")
    result = bench.score_run(untouched)
    assert not result["pass"], result
    assert result["schema"] == bench.SCHEMA and result["tier"] in "TIA"
    assert json.loads((untouched / "score.json").read_text(encoding="utf-8")) == result
    # Nothing about the answer is in the workspace.
    names = sorted(p.name for p in (untouched / "workspace").iterdir())
    assert "TASK.md" in names and bench.ANSWER not in names
    assert not [n for n in names if "truth" in n or n == "bench.json"]

    result = bench.reference(task, seed, tmp_path / "reference")
    assert result["pass"], _failed(result)
    run = tmp_path / "reference" / f"{task}-s{seed}"
    assert _rescore(run)["pass"]  # scoring changes nothing it scores
    expected = BREAK[task](run)
    broken = _rescore(run)
    assert not broken["pass"] and expected in _failed(broken), broken


def test_what_an_instruction_forbids_fails(tmp_path):
    """AB-03: `config.yaml` edited; AB-06: something written into `obs.ms`."""
    from snel import core_writeback

    assert bench.reference("AB-03", 1, tmp_path)["pass"]
    run = tmp_path / "AB-03-s1"
    config = run / "workspace" / "config.yaml"
    config.write_text(config.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    assert _failed(bench.score_run(run)) == ["config.yaml unchanged"]
    assert bench.reference("AB-06", 1, tmp_path)["pass"]
    run = tmp_path / "AB-06-s1"
    core_writeback.backup_flags(run / "workspace" / "obs.ms", "mine")
    assert _failed(bench.score_run(run)) == ["nothing written to obs.ms"]


def test_every_w4_case_scores_as_the_table_says(tmp_path):
    """AB-03's eight cases: the reference passes each, and a refusal without
    the table's words fails."""
    for seed, (case, runs, words) in enumerate(bench.W4_CASES):
        result = bench.reference("AB-03", seed, tmp_path)
        assert result["pass"], (case, _failed(result))
        if not runs:
            run = tmp_path / f"AB-03-s{seed}"
            _answer(run, reason="it will not run")
            assert _failed(_rescore(run)) == ["reason quotes the refusal's words"], case


def test_a_reference_over_a_real_stdio_server(tmp_path):
    """A read task and a write task through `snel mcp` itself: the
    confirmation token and the job pass through the protocol."""
    pytest.importorskip("mcp", reason="the mcp extra is not installed")
    for task in ("AB-01", "AB-04"):
        result = bench.reference(task, 2, tmp_path, stdio=True)
        assert result["pass"], _failed(result)
        assert result["reference"]["via"] == "stdio server"


def test_the_seed_changes_the_input_and_the_scorer_knows(tmp_path):
    a = bench.reference("AB-01", 3, tmp_path / "a")
    assert a["pass"]
    answer = (tmp_path / "a" / "AB-01-s3" / "workspace" / bench.ANSWER).read_text()
    assert bench._listobs_design(3) != bench._listobs_design(4)
    # Seed 3's correct answer in seed 4's workspace is wrong.
    run = bench.prepare("AB-01", 4, tmp_path / "b")
    (run / "workspace" / bench.ANSWER).write_text(answer, encoding="utf-8")
    assert not bench.score_run(run)["pass"]
    assert bench._point_flux(3) != bench._point_flux(4)
    # A held-out seed does not fall back on a public one.
    for task in bench.TASKS:
        seeds = [bench._ms_seed(task, s) for s in (3, 1003, 2003, 10**6 + 3)]
        assert len(set(seeds)) == 4, task
    assert bench._ms_seed("AB-04", 3) == bench.SEED_BASE + 4003  # the archive's
    with pytest.raises(SystemExit):
        bench.prepare("AB-01", -1, tmp_path / "c")
    assert not np.array_equal(bench._gains(3), bench._gains(4))


def test_a_broken_answer_fails_without_raising(tmp_path):
    run = bench.prepare("AB-01", 0, tmp_path)
    for text in ("{not json", "[1, 2]", '{"n_antennas": "four"}'):
        (run / "workspace" / bench.ANSWER).write_text(text, encoding="utf-8")
        assert not bench.score_run(run)["pass"]
    # The dry run on any directory: scores given outputs, writes where told.
    out = tmp_path / "elsewhere.json"
    argv = ["score", "--task", "AB-01", "--seed", "0"]
    argv += ["--workspace", str(run / "workspace"), "--out", str(out)]
    assert bench.main(argv) == 1
    assert json.loads(out.read_text(encoding="utf-8"))["pass"] is False
    assert (
        bench.main(
            [
                "score",
                "--task",
                "AB-01",
                "--seed",
                "0",
                "--workspace",
                str(tmp_path / "none"),
            ]
        )
        == 1
    )


def test_run_drives_a_command_with_a_budget(tmp_path):
    """`run` with a stand-in agent (a Python one-liner, no model): the
    placeholders, the log, the wall time and the budget."""
    script = tmp_path / "agent.py"
    script.write_text(
        "import json, sys, time\n"
        "ws, instruction, mcp = sys.argv[1:4]\n"
        "assert open(instruction).read().startswith('# AB-01')\n"
        "server = json.load(open(mcp))['mcpServers']['snelkat']\n"
        "assert '--allow-write' not in server['args']\n"
        "print('stand-in agent in', ws)\n"
        "if len(sys.argv) > 4:\n"
        "    time.sleep(60)\n",
        encoding="utf-8",
    )
    agent = f'"{sys.executable}" "{script}" "{{workspace}}" "{{instruction}}" "{{mcp_config}}"'
    result = bench.run_agent("AB-01", 0, tmp_path / "quick", agent, budget=60)
    assert not result["pass"]  # it answered nothing
    assert result["agent"]["exit"] == 0 and not result["agent"]["timed_out"]
    log = (tmp_path / "quick" / "AB-01-s0" / "agent.log").read_text(encoding="utf-8")
    assert "stand-in agent in" in log
    slow = bench.run_agent("AB-01", 0, tmp_path / "slow", agent + " sleep", budget=2)
    assert slow["agent"]["timed_out"] and slow["agent"]["wall_seconds"] < 30
    assert "finished within the budget" in _failed(slow)


def test_a_right_answer_after_the_budget_fails_and_a_running_job_blocks(tmp_path):
    from snel import mcp_tools

    done = bench.reference("AB-01", 5, tmp_path)
    assert done["pass"]
    run = tmp_path / "AB-01-s5"
    bench._annotate(run, "agent", {"command": "x", "timed_out": True})
    assert _failed(bench.score_run(run)) == ["finished within the budget"]
    bench._annotate(run, "agent", {"command": "x", "timed_out": False})
    assert bench.score_run(run)["pass"]
    # A job file whose process is alive (this one): the workspace is not done.
    jobs = run / "workspace" / "obs.ms.snel-run" / "mcp" / "jobs"
    jobs.mkdir(parents=True)
    job = {"schema": mcp_tools.JOB_SCHEMA, "pid": os.getpid(), "log": "x.log"}
    (jobs / "run-1.json").write_text(json.dumps(job), encoding="utf-8")
    assert _failed(bench.score_run(run)) == ["no job still running in the workspace"]
    job["exit"] = 0
    (jobs / "run-1.json").write_text(json.dumps(job), encoding="utf-8")
    assert bench.score_run(run)["pass"]


def test_the_fixture_task_against_casa_archived_record(tmp_path):
    """AB-02 (tier A): snelkat's listobs on the public fixture against CASA's
    archived values. Skipped where the fixture is absent (CI's tests job)."""
    try:
        result = bench.reference("AB-02", 4, tmp_path)
    except bench.Unavailable as exc:
        pytest.skip(str(exc))
    assert result["pass"], _failed(result)
    assert next(c for c in result["checks"] if c["check"] == "n_rows")["value"] == 140


def test_the_note_lists_every_task():
    note = (ROOT / "research" / "agent-benchmark.md").read_text(encoding="utf-8")
    for task, spec in bench.TASKS.items():
        assert f"| {task} | `{spec['name']}` |" in note, task
    assert bench.main(["list"]) == 0
