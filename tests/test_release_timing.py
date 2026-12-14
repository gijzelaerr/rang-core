# SPDX-License-Identifier: MIT
"""tools/release_timing.py (issue #407): what it reads from a run directory,
the CHANGELOG table, the disk check, and a whole `run` with a stand-in
rang-core (POSIX: the stand-in is a shell script)."""

import importlib.util
import json
import stat
import sys
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parents[1] / "tools" / "release_timing.py"
if not TOOL.exists():
    pytest.skip("tools/ is not in this tree", allow_module_level=True)
_spec = importlib.util.spec_from_file_location("release_timing", TOOL)
rt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rt)


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8", newline="\n")


def test_build_spec():
    assert rt.build("0.7.0=/v/bin/rang-core") == ("0.7.0", "/v/bin/rang-core")
    for bad in ("0.7.0", "=x", "0.7.0="):
        with pytest.raises(Exception, match="VERSION=PATH"):
            rt.build(bad)


def test_stage_details_read_the_run_directory(tmp_path):
    run = tmp_path / "run"
    _write(
        run / "state.json",
        {"stages": {"calibrate": {"status": "done", "seconds": 12.5}}},
    )
    _write(
        run / "profile" / "calibrate.json",
        {"cpu": {"self": {"user": 3}}, "memory": {"peak_rss_bytes": 9}, "io": None},
    )
    secs = {"total": 4.0, "read": 1.0, "prepare": 0.5, "solve": 2.0, "write": 0.5}
    _write(
        run / "calibrate" / "summary.json",
        {"steps": [{"type": "K", "name": "K", "seconds": secs}, {"type": "x"}]},
    )
    got = rt.stage_details(run, "calibrate")
    assert got["state_status"] == "done" and got["state_seconds"] == 12.5
    assert got["profile"]["cpu"] == {"self": {"user": 3}}
    assert got["terms"] == [{"type": "K", "name": "K", "seconds": secs}]
    _write(run / "image" / "f" / "img-report.json", {"seconds": {"read": 1.5}})
    _write(run / "image" / "f" / "other.json", {"seconds": {"read": 9}})
    got = rt.stage_details(run, "image")
    assert got == {"gemclean_seconds": {"image/f/img-report.json": {"read": 1.5}}}
    # An older release: no state entry, no profile.
    assert rt.stage_details(run, "flag") == {}


def _result(pairs):
    runs = {}
    for k in range(pairs):
        for version, scale in (("0.6.0", 2.0), ("0.7.0", 1.0)):
            stages = {
                "flag": {
                    "rc": 0,
                    "seconds": 100 * scale + k,
                    "cpu_seconds": 800 * scale,
                    "max_rss_gb": 3.0,
                },
                "image": {"rc": 1 if version == "0.7.0" else 0, "seconds": 5},
            }
            runs[f"{version}-{k + 1}"] = {
                "version": version,
                "result": {"stages": stages},
            }
    return {
        "release": "0.7.0",
        "previous": "0.6.0",
        "host": "nash",
        "threads": 32,
        "date": "2026-12-15",
        "runs": runs,
    }


def test_table_gives_medians_ratios_and_skips_failed_stages():
    text = rt.table(_result(3))
    lines = text.splitlines()
    assert lines[0].startswith("| input | stage | 0.6.0 wall s | 0.7.0 wall s |")
    flag = next(line for line in lines if "| flag |" in line)
    # Medians over the three pairs: 201 and 101.
    assert flag == "| MS | flag | 201.0 | 101.0 | 0.50 | 1,600 → 800 | 3.00 → 3.00 |"
    image = next(line for line in lines if "| image |" in line)
    assert "| 5.0 | – | – |" in image  # 0.7.0's image failed
    assert "Host nash, 32 threads" in text


def test_table_of_fixture_runs():
    stages = {"image": {"rc": 0, "seconds": 10, "cpu_seconds": 70, "max_rss_gb": 2}}
    result = _result(1)
    for run in result["runs"].values():
        run["result"] = {"dev-img-3k": {"rc": 0, "stages": stages}}
    assert "| dev-img-3k | image | 10.0 | 10.0 | 1.00 |" in rt.table(result)


def test_no_room_for_the_copy_is_refused(tmp_path, monkeypatch):
    src = tmp_path / "x.ms"
    src.mkdir()
    (src / "table.f0").write_bytes(bytes(1000))
    assert rt.room_for(src, tmp_path / "out") is None

    class Usage:
        free = 1050

    monkeypatch.setattr(rt.shutil, "disk_usage", lambda _: Usage)
    assert "needs" in rt.room_for(src, tmp_path / "out")


def test_run_refuses_bad_arguments(tmp_path):
    base = ["run", "--release", "0.7.0=a", "--out", str(tmp_path)]
    with pytest.raises(SystemExit, match="one version"):
        rt.main([*base, "--previous", "0.7.0=b", "--fixture", "dev-cal"])
    with pytest.raises(SystemExit, match="--ms with --config, or --fixture"):
        rt.main([*base, "--previous", "0.6.0=b"])
    with pytest.raises(SystemExit, match="needs --config"):
        rt.main([*base, "--previous", "0.6.0=b", "--ms", "x.ms"])


FAKE = """#!/bin/sh
# rang-core <stage> CONFIG MS --run-dir RUN: a stage that records itself.
exec {python} - "$@" <<'EOF'
import json, os, sys
stage, config, ms, _, run = sys.argv[1:6]
os.makedirs(os.path.join(run, "profile"), exist_ok=True)
path = os.path.join(run, "state.json")
state = json.load(open(path)) if os.path.exists(path) else {{"stages": {{}}}}
state["stages"][stage] = {{"status": "done", "seconds": 0.1,
                          "profile_env": os.environ.get("RANG_PROFILE")}}
json.dump(state, open(path, "w"))
json.dump({{"cpu": {{}}, "memory": {{}}}},
          open(os.path.join(run, "profile", stage + ".json"), "w"))
open(os.path.join(ms, "written-by-" + stage), "w").write("{version}")
EOF
"""


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in is a sh script")
def test_run_on_an_ms_copy(tmp_path):
    ms = tmp_path / "in" / "d.ms"
    ms.mkdir(parents=True)
    (ms / "table.dat").write_bytes(b"x" * 100)
    config = tmp_path / "in" / "d.yaml"
    config.write_text("run: {}\n", encoding="utf-8")
    exes = {}
    for version in ("0.6.0", "0.7.0"):
        exe = tmp_path / version / "rang-core"
        exe.parent.mkdir()
        exe.write_text(FAKE.format(python=sys.executable, version=version))
        exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
        exes[version] = exe
    out, results = tmp_path / "out", tmp_path / "results"
    rc = rt.main(
        [
            "run",
            "--release",
            f"0.7.0={exes['0.7.0']}",
            "--previous",
            f"0.6.0={exes['0.6.0']}",
            "--ms",
            str(ms),
            "--config",
            str(config),
            "--stages",
            "flag",
            "calibrate",
            "--out",
            str(out),
            "--results",
            str(results),
        ]
    )
    assert rc == 0
    result = json.loads((results / "0.7.0.json").read_text(encoding="utf-8"))
    assert result == json.loads((out / "timing.json").read_text(encoding="utf-8"))
    assert list(result["runs"]) == ["0.6.0", "0.7.0"]  # the previous one first
    for version in ("0.6.0", "0.7.0"):
        stages = result["runs"][version]["result"]["stages"]
        assert list(stages) == ["flag", "calibrate"]
        for got in stages.values():
            assert got["rc"] == 0 and got["state_status"] == "done"
            assert "profile" in got
        state = json.loads(
            (out / version / "run" / "state.json").read_text(encoding="utf-8")
        )
        assert state["stages"]["flag"]["profile_env"] == "1"
        assert not (out / version / "d.ms").exists()  # the copy is removed
    # The input MS is untouched.
    assert sorted(p.name for p in ms.iterdir()) == ["table.dat"]
    assert result["builds"]["0.7.0"]["rang_core"] == str(exes["0.7.0"])
