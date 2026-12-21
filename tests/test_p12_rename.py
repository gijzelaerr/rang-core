# SPDX-License-Identifier: MIT
"""Task P12 (research/p12-rename.md): the package is `snelkat`, the extension
`snel._core`, the distribution `snel`; the old name `rangtoy` is gone."""

import importlib.metadata
import importlib.util
import subprocess
import sys


def test_old_package_name_is_not_importable():
    assert importlib.util.find_spec("rangtoy") is None


def test_package_and_extension_names():
    import snel
    import snel._core

    assert snel.__name__ == "rang"
    assert snel._core.__name__ == "snel._core"


def test_distribution_is_snelkat_core():
    dist = importlib.metadata.distribution("snelkat")
    assert dist.metadata["Name"] == "snel"
    scripts = {
        e.name: e.value for e in dist.entry_points if e.group == "console_scripts"
    }
    # gemclean joined the wheel as a console script in task G8 (research/g8-wheel.md).
    assert scripts == {
        "snel": "snel.core_cli:main",
        "gemclean": "snel.gemclean:main",
    }


def test_isolated_interpreter_finds_no_rangtoy():
    # The installed environment, not this test session's sys.path, decides.
    code = "import importlib.util as u; import snel, snel._core; print(u.find_spec('rangtoy'))"
    out = subprocess.run(
        [sys.executable, "-c", code], check=True, capture_output=True, text=True
    )
    assert out.stdout.strip() == "None"
