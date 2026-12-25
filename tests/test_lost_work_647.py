# SPDX-License-Identifier: MIT
"""Issue #647: work that was skipped, or state that could not be read, behind
exit 0. The first reproducers are in test_silent_failures.py; these check the
messages and the neighbouring cases."""

import json
import os
import subprocess
import sys

import pytest
from snel import core_cli, core_pipeline, report


def _exit(capsys, *argv):
    with pytest.raises(SystemExit) as exc:
        core_cli.main([str(a) for a in argv])
    return exc.value.code, capsys.readouterr().err


@pytest.mark.parametrize(
    "config, force, text",
    [
        ("run: {stages: []}", ["image"], "--force image: not in run.stages (empty)"),
        ("run: {stages: []}", ["all"], "run.stages is empty: nothing to run"),
        ("run: {stages: []}", [], "run.stages is empty: nothing to run"),
        ("run: {stages: [flag]}", ["image"], "not in run.stages (flag)"),
        ("run: {stages: [flag, apply]}", ["average"], "averaging is off"),
        (
            "run: {stages: [flag]}\naverage: {chanbin: 2}",
            ["average"],
            "no stage after flag",
        ),
    ],
)
def test_run_refuses_work_it_would_drop(tmp_path, capsys, config, force, text):
    path = tmp_path / "config.yaml"
    path.write_text(f"version: 1\n{config}\n", encoding="utf-8")
    argv = ["--no-receipt", "run", path, tmp_path / "missing.ms"]
    code, err = _exit(capsys, *argv, *(["--force", *force] if force else []))
    assert code == 2 and text in err, err


@pytest.mark.parametrize("kind", ["flag", "weight"])
@pytest.mark.parametrize("state", ["", '{"stages":', "[]", "{}", '{"stages": [1]}'])
def test_restore_names_the_state_it_cannot_read(tmp_path, capsys, kind, state):
    ms = tmp_path / "x.ms"
    ms.mkdir()
    run = core_pipeline.default_run_dir(ms)
    run.mkdir()
    (run / "state.json").write_text(state, encoding="utf-8")
    code, err = _exit(capsys, f"{kind}versions", ms, "restore", "original")
    assert code == 2 and "state.json cannot be read" in err, err


@pytest.mark.parametrize("kind", ["flag", "weight"])
def test_restore_still_reads_a_good_state(tmp_path, capsys, monkeypatch, kind):
    ms = tmp_path / "x.ms"
    ms.mkdir()
    run = core_pipeline.default_run_dir(ms)
    run.mkdir()
    entry = {"status": "running", "pid": os.getpid()}
    (run / "state.json").write_text(json.dumps({"stages": {"flag": entry}}))
    for alive, text in ((True, "flag is running on"), (False, "does not exist")):
        monkeypatch.setattr(core_pipeline, "_alive", lambda _, alive=alive: alive)
        code, err = _exit(capsys, f"{kind}versions", ms, "restore", "original")
        assert code == 2 and text in err, err


@pytest.mark.parametrize("state", ["", '{"stages":', "[]", '{"stages": [1]}'])
def test_report_writes_nothing_for_a_damaged_state(tmp_path, capsys, state):
    (tmp_path / "state.json").write_text(state, encoding="utf-8")
    assert report.main([str(tmp_path), "--no-ms"]) == 2
    assert "state.json" in capsys.readouterr().err
    assert not (tmp_path / "report").exists()


def test_report_shows_a_table_it_cannot_read(tmp_path):
    (tmp_path / "state.json").write_text("{}", encoding="utf-8")
    path = tmp_path / "calibrate" / "gain.G"
    path.mkdir(parents=True)
    (path / "table.dat").write_bytes(b"cut")
    assert report.main([str(tmp_path), "--no-ms"]) == 0
    out = tmp_path / "report"
    got = json.loads((out / "report.json").read_text(encoding="utf-8"))
    (table,) = got["calibration"]["tables"]
    assert "cannot be read" in table["error"]
    page = (out / "report.html").read_text(encoding="utf-8")
    assert "gain.G (unreadable)" in page and "cannot be read" in page


@pytest.fixture
def held_run(tmp_path, monkeypatch):
    """An MS whose run directory another process has locked, with a running
    stage in its state that `_alive` cannot confirm, as on Windows."""
    ms = tmp_path / "x.ms"
    ms.mkdir()
    run = core_pipeline.default_run_dir(ms)
    run.mkdir()
    entry = {"status": "running", "pid": 1, "host": "elsewhere"}
    (run / "state.json").write_text(json.dumps({"stages": {"flag": entry}}))
    monkeypatch.setattr(core_pipeline, "_alive", lambda _: False)
    code = (
        "import sys; from snel import core_pipeline\n"
        "with core_pipeline.hold_run_dir(sys.argv[1]):\n"
        "    print('held', flush=True); sys.stdin.read()"
    )
    with subprocess.Popen(
        [sys.executable, "-c", code, str(run)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as holder:
        assert holder.stdout.readline().strip() == "held"
        yield ms
        holder.stdin.close()


@pytest.mark.parametrize(
    "argv",
    [("flag", "save"), ("flag", "restore"), ("weight", "restore")],
)
def test_versions_are_refused_while_a_process_holds_the_run(held_run, capsys, argv):
    kind, mode = argv
    code, err = _exit(capsys, f"{kind}versions", held_run, mode, "original")
    assert code == 2 and "in use by another snelkat command" in err, err


def test_the_run_stays_locked_during_a_save(tmp_path, monkeypatch):
    from snel.formats import flagversions

    ms = tmp_path / "x.ms"
    ms.mkdir()
    run = core_pipeline.default_run_dir(ms)
    seen = []

    def save(*_, **__):
        if run.exists():
            with (
                pytest.raises(core_pipeline.Refused, match="in use"),
                core_pipeline.hold_run_dir(run),
            ):
                pass
        seen.append(run.exists())

    monkeypatch.setattr(flagversions, "save", save)
    core_cli.main(["flagversions", str(ms), "save", "a"])
    assert not run.exists()  # nothing to lock, and none is made
    run.mkdir()
    core_cli.main(["flagversions", str(ms), "save", "a"])
    assert seen == [False, True]
    with core_pipeline.hold_run_dir(run):  # released again
        pass
