# SPDX-License-Identifier: MIT
"""Issue #502: selfcal skips the solve of a round whose model is empty (no
clean component) with a warning, and applies the last solved round's gains
again (unit gains when none), instead of solving against a zero model. The
MS and the stand-in gemclean are C5's (tests/test_c5_selfcal.py), run
through a Python script so that Windows runs them too."""

import importlib.util
import json
import os
import sys
import textwrap
from pathlib import Path

import numpy as np
import pytest
from snel import core_cli, core_model, core_ms, core_ms_write, report

ROOT = Path(__file__).resolve().parents[1]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


c5 = _load("test_c5_selfcal", ROOT / "tests/test_c5_selfcal.py")
g6 = c5.g6

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


def write_model(path, flux):
    image = np.zeros((32, 32))
    image[16, 16] = flux
    g6.write_fits(path, image, 2.0 / 3600, c5.CENTRE)
    return path


def fake_gemclean(tmp_path, empty_in=()):
    """A stand-in gemclean writing `<name>-model.fits` (a c5.FLUX Jy point
    at the phase centre, or all zero when the image directory is one of
    `empty_in`, e.g. `round-2`) and `<name>-image.fits`."""
    point = write_model(tmp_path / "point-model.fits", c5.FLUX)
    zero = write_model(tmp_path / "zero-model.fits", 0.0)
    script = tmp_path / "fake-gemclean.py"
    script.write_text(
        textwrap.dedent(
            f"""\
            import shutil, sys
            from pathlib import Path
            a = sys.argv[1:]
            name = a[a.index("-name") + 1]
            empty = Path(name).parent.name in {list(empty_in)!r}
            shutil.copyfile({str(zero)!r} if empty else {str(point)!r},
                            name + "-model.fits")
            open(name + "-image.fits", "w").write("fake\\n")
            """
        ),
        encoding="utf-8",
    )
    if os.name == "nt":
        path = tmp_path / "fake-gemclean.cmd"
        path.write_text(f'@"{sys.executable}" "{script}" %*\r\n', encoding="utf-8")
    else:
        path = tmp_path / "fake-gemclean"
        path.write_text(
            f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n', encoding="utf-8"
        )
        path.chmod(0o755)
    return path


def write_config(tmp_path, gemclean, rounds=2):
    terms = "[{type: Sp, solint: 3}" + (
        ", {type: Sa, solint: 3}]" if rounds > 1 else "]"
    )
    text = textwrap.dedent(
        f"""\
        version: 1
        fields: {{target: [TGT]}}
        image: {{gemclean: '{gemclean.as_posix()}', size: 32, scale: 2asec}}
        selfcal:
          rounds: {rounds}
          terms: {terms}
          refant: m001
          input_column: DATA
        """
    )
    path = tmp_path / "config.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def run_selfcal(tmp_path, empty_in=(), rounds=2):
    tmp_path.mkdir(parents=True, exist_ok=True)
    ms, _, _ = c5.make_ms(tmp_path / "x.ms", "pa")
    config = write_config(tmp_path, fake_gemclean(tmp_path, empty_in), rounds)
    core_cli.dispatch(["selfcal", str(config), str(ms)])
    run = Path(str(ms) + ".snel-run")
    summary = json.loads((run / "selfcal" / "summary.json").read_text("utf-8"))
    with core_ms.open_table(ms) as t:
        data = t.getcol("DATA")
        out = t.getcol("CORRECTED_DATA")
    return summary, data, out


def test_empty_model_reads_every_model_image(tmp_path):
    name = tmp_path / "img"
    assert not core_model.empty_model(name)  # no model image: not decided here
    write_model(tmp_path / "img-model.fits", 0.0)
    assert core_model.empty_model(name)
    write_model(tmp_path / "img-model.fits", 1e-30)
    assert not core_model.empty_model(name)
    # channels_out > 1: <name>-000k-model.fits, any non-zero channel counts
    write_model(tmp_path / "img-0000-model.fits", 0.0)
    write_model(tmp_path / "img-0001-model.fits", 0.0)
    assert core_model.empty_model(name, channels_out=2)
    write_model(tmp_path / "img-0001-model.fits", -0.5)
    assert not core_model.empty_model(name, channels_out=2)
    assert [p.name for p in core_model.model_paths(name, 2)] == [
        "img-0000-model.fits",
        "img-0001-model.fits",
    ]


def test_an_empty_model_skips_the_solve_and_applies_unit_gains(tmp_path, capsys):
    summary, data, out = run_selfcal(tmp_path, empty_in=("round-1", "round-2"))
    (field,) = summary["fields"]
    for r in field["rounds"]:
        assert r["skipped"] == "empty model"
        assert r["gains_from"] == "unit"
        assert r["solve"] is None and r["store"] is None
        assert r["model"] == {"empty": True}
        assert r["apply"]["rows"] > 0  # the round still applies (unit gains)
    run = tmp_path / "x.ms.snel-run" / "selfcal" / "TGT"
    assert not list(run.rglob("gains.qc"))
    assert len(summary["warnings"]) == 2
    assert "round 1: image 1 has an empty model" in summary["warnings"][0]
    assert "unit gains are applied" in summary["warnings"][1]
    assert "snel: warning: selfcal: field TGT: round 2" in capsys.readouterr().err
    # `solve: null` is what such a round has, not damage.
    assert report.main([str(run.parents[1]), "--no-ms"]) == 0
    got = json.loads((run.parents[1] / "report" / "report.json").read_text("utf-8"))
    assert got["unreadable"] == [] and "warning" not in capsys.readouterr().err
    assert [r["solve"] for r in got["selfcal"]] == [{}, {}]
    # The old solve against the zero model gave unit gains: output = input.
    assert np.array_equal(out, data.astype(np.complex64))


def test_a_non_empty_model_solves_every_round(tmp_path):
    summary, data, out = run_selfcal(tmp_path)
    (field,) = summary["fields"]
    assert "warnings" not in summary
    for r in field["rounds"]:
        assert "skipped" not in r and "gains_from" not in r
        assert r["solve"]["type"] == r["term"]["type"]
        assert Path(r["store"]).is_dir()
    assert not np.array_equal(out, data.astype(np.complex64))  # gains applied


def test_an_empty_later_round_keeps_the_last_solved_gains(tmp_path):
    one, _, out_one = run_selfcal(tmp_path / "one", rounds=1)
    assert "warnings" not in one
    two, _, out_two = run_selfcal(tmp_path / "two", empty_in=("round-2",))
    r1, r2 = two["fields"][0]["rounds"]
    assert "skipped" not in r1 and Path(r1["store"]).is_dir()
    assert r2["skipped"] == "empty model" and r2["gains_from"] == 1
    assert r2["store"] is None
    (warning,) = two["warnings"]
    assert warning == (
        "selfcal: field TGT: round 2: image 2 has an empty model (no clean "
        "component); its Sa solve is skipped and round 1's gains are applied again"
    )
    # Round 2 applied round 1's Sp gains again: the one-round output.
    assert np.array_equal(out_two, out_one)
