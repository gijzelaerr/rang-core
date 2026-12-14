# SPDX-License-Identifier: MIT
"""Issue #316: the quickstart from the package alone (`rang-core example`)."""

import subprocess
import sys
from pathlib import Path

import pytest
from rang import example
from rang.core_cli import main

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("name", ["config.yaml", "strategy.yaml"])
def test_the_packaged_configuration_is_a_byte_copy(name):
    package = ROOT / "python" / "rang" / "data" / "examples" / "ms-to-image" / name
    assert (
        package.read_bytes() == (ROOT / "examples" / "ms-to-image" / name).read_bytes()
    )


def test_every_example_lists_files_that_exist():
    for name in example.EXAMPLES:
        assert all(p.is_file() for p in example.files(name))


def test_ms_to_image_writes_the_ms_and_its_configuration(tmp_path):
    # A fresh process, as tests/test_a1_simtruth.py: the generator forks a
    # pool, and a fork from a threaded pytest-xdist worker can hang on Linux.
    out = tmp_path / "work"
    cmd = "from rang.core_cli import main; main(sys.argv[1:])"
    done = subprocess.run(
        [
            sys.executable,
            "-c",
            f"import sys; {cmd}",
            "example",
            "ms-to-image",
            str(out),
            "--workers",
            "1",
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=600,
    )
    for name in ("a1-small.ms", "config.yaml", "strategy.yaml", "truth.json"):
        assert (out / name).exists(), name
    assert "rang-core run" in done.stdout
    from rang import core_config

    config = core_config.validate(core_config.load(out / "config.yaml"), ["flag"])
    assert Path(config["flag"]["strategy"]).name == "strategy.yaml"


def test_refuses_to_overwrite_and_writes_nothing(tmp_path, capsys):
    (tmp_path / "config.yaml").write_text("mine", encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        main(["example", "ms-to-image", str(tmp_path)])
    assert exc.value.code == 2
    assert "config.yaml already there" in capsys.readouterr().err
    assert (tmp_path / "config.yaml").read_text(encoding="utf-8") == "mine"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["config.yaml"]
