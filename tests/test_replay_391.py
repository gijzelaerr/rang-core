# SPDX-License-Identifier: MIT
"""Issue #391: `rang-core replay RECEIPT` reruns the quickstart and finds
the same outputs, apart from run times; a changed output or input is named."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import rang
from rang import replay

CMD = "import sys; from rang.core_cli import main; main(sys.argv[1:])"


# The subprocesses import this checkout's rang from any directory.
ENV = {
    **os.environ,
    "PYTHONPATH": os.pathsep.join(
        [
            Path(rang.__file__).resolve().parents[1].as_posix(),
            os.environ.get("PYTHONPATH", ""),
        ]
    ),
}


def _rang(*args, cwd=None, check=True):
    return subprocess.run(
        [sys.executable, "-c", CMD, *map(str, args)],
        cwd=cwd,
        env=ENV,
        capture_output=True,
        text=True,
        check=check,
        timeout=900,
    )


@pytest.fixture(scope="module")
def quickstart(tmp_path_factory):
    root = tmp_path_factory.mktemp("replay")
    for name in ("work", "fresh"):
        _rang("example", "ms-to-image", root / name, "--workers", "1")
    _rang("run", "config.yaml", "a1-small.ms", cwd=root / "work")
    (receipt,) = (root / "work" / "a1-small.ms.rang-run" / "receipts").glob(
        "run-*.rang-receipt.json"
    )
    return root, receipt


def test_the_quickstart_run_reproduces(quickstart):
    root, receipt = quickstart
    into = root / "replay-same"
    fresh = (root / "fresh" / "a1-small.ms").as_posix()
    done = _rang(
        "replay",
        receipt,
        "--into",
        into,
        "--input",
        f"a1-small.ms={fresh}",
        check=False,
    )
    assert done.stdout.startswith("rang-core replay: reproduced"), done.stdout
    report = json.loads((into / "replay.json").read_text(encoding="utf-8"))
    assert report["verdict"] == "reproduced"
    status = {r["path"]: r["status"] for r in report["inputs"]}
    assert status == {"config.yaml": "same", "a1-small.ms": "unverified"}
    assert {r["status"] for r in report["outputs"]} == {"same apart from times"}
    assert report["exit"] == {"recorded": 0, "now": 0}
    assert (into / "replay.rang-receipt.json").is_file()


def test_a_modified_input_needs_its_state_before_the_command(quickstart):
    _root, receipt = quickstart
    done = _rang("replay", receipt, "--check", check=False)
    assert done.returncode == 3
    assert "a1-small.ms: modified by the command" in done.stdout
    assert "--input a1-small.ms=PATH" in done.stdout


def test_a_changed_output_and_a_changed_input_are_named(quickstart, tmp_path):
    root, receipt = quickstart
    original = root / "work"
    # A copy of the original run with one byte of its restored image changed.
    work = tmp_path / "work"
    import shutil

    shutil.copytree(original, work)
    image = work / "a1-small.ms.rang-run" / "image" / "SIM-TARGET" / "image-image.fits"
    data = bytearray(image.read_bytes())
    data[-1] ^= 1
    image.write_bytes(data)
    fresh = (root / "fresh" / "a1-small.ms").as_posix()
    report = replay.replay(
        receipt,
        into=tmp_path / "out",
        given={"a1-small.ms": fresh},
        cwd=work,
        log=lambda text: None,
    )
    assert report["verdict"] == "differs"
    (run,) = [r for r in report["outputs"] if r["path"].endswith(".rang-run")]
    assert run["files"] == ["image/SIM-TARGET/image-image.fits"], report

    (work / "config.yaml").write_text("# changed\n", encoding="utf-8")
    report = replay.replay(
        receipt, given={"a1-small.ms": fresh}, cwd=work, check_only=True
    )
    assert report["verdict"] == "inputs changed"
    assert report["inputs"][0] == {
        "path": "config.yaml",
        "source": (work / "config.yaml").as_posix(),
        "status": "changed",
    }


def test_run_times_are_not_results():
    roots = ["/a/work", "/b"]
    windows = {"ms": "C:\\b\\x.ms"}
    assert replay._strip(windows, ["C:/b"]) == {"ms": "<root>/x.ms"}
    left = {
        "ms": "/a/work/x.ms",
        "seconds": {"wall": 1.0},
        "flag_version": "f_20261215T025327Z",
        "n": 3,
    }
    right = {
        "ms": "/b/x.ms",
        "seconds": {"wall": 2.0},
        "flag_version": "f_20261215T030015Z",
        "n": 3,
    }
    assert replay._strip(left, roots) == replay._strip(right, roots)
    assert replay._strip({**left, "n": 4}, roots) != replay._strip(right, roots)
    assert replay._normal_name("flags.rang_flag_20261215T025327Z/table.dat") == (
        "flags.rang_flag_<time>/table.dat"
    )
    assert replay._skipped("receipts/index.json") and replay._skipped("a/table.lock")
