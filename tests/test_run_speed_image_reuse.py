# SPDX-License-Identifier: MIT
"""research/run-speed.md H1: selfcal round 1 takes the `image` stage's
images when that stage imaged the same data with the same arguments, and
runs GeMClean when anything differs. A stand-in gemclean counts its runs."""

import json
import os
import textwrap
from pathlib import Path

import numpy as np
import pytest
import test_c5_selfcal as c5
from snel import core_cli
from snel import core_pipeline as pipe
from snel import core_writeback as wb

pytestmark = [
    pytest.mark.skipif(os.name != "posix", reason="POSIX only (a shell gemclean)"),
    pytest.mark.skipif(
        not c5.core_ms_write.has_creator(),
        reason="extension built without the table writer",
    ),
]


def counting_gemclean(tmp_path):
    """c5's stand-in, which also writes a report and a residual whose
    bytes depend on the data column, and logs each run's -name."""
    template = tmp_path / "template-model.fits"
    image = np.zeros((32, 32))
    image[16, 16] = c5.FLUX
    c5.g6.write_fits(template, image, 2.0 / 3600, c5.CENTRE)
    runs = tmp_path / "runs.txt"
    path = tmp_path / "fake-gemclean"
    path.write_text(
        "#!/bin/sh\n"
        'all="$*"\n'
        "while [ $# -gt 0 ]; do\n"
        '  [ "$1" = -name ] && name=$2\n'
        '  [ "$1" = -data-column ] && col=$2\n'
        "  shift\n"
        "done\n"
        f'echo "$name" >> "{runs}"\n'
        f'cp "{template}" "$name-model.fits"\n'
        'echo fake > "$name-image.fits"\n'
        'echo "$col" > "$name-residual.fits"\n'
        'echo "$all" > "$name-report.json"\n'
        'echo "12 components, 1 major cycles, stop Threshold"\n',
        encoding="utf-8",
    )
    path.chmod(0o755)
    return path, runs


def setup(tmp_path, extra=""):
    ms, _, _ = c5.make_ms(tmp_path / "x.ms", "pa")
    gem, runs = counting_gemclean(tmp_path)
    config = tmp_path / "config.yaml"
    config.write_text(
        textwrap.dedent(
            f"""\
            version: 1
            fields: {{target: [TGT]}}
            image: {{gemclean: {gem}, size: 32, scale: 2asec, fields: [target]}}
            selfcal:
              rounds: 2
              terms: [{{type: Sp, solint: 3}}, {{type: Sa, solint: 3}}]
              refant: m001
            """
        )
        + extra,
        encoding="utf-8",
    )
    # An apply of this run directory: CORRECTED_DATA, copied into CORRECTED_1GC.
    with wb.WriteBack(ms, stage="test") as w:
        w.ensure_column("CORRECTED_DATA", init="data")
    run = pipe.RunDir(Path(str(ms) + ".snel-run"), ms)
    with run.locked():
        run.state["stages"]["apply"] = {
            "status": "done",
            "started": "2026-11-30T00:00:00+00:00",
            "finished": "2026-11-30T00:00:01+00:00",
        }
        run.save()
    return ms, config, runs, run


def selfcal_summary(run):
    return json.loads((run.path / "selfcal" / "summary.json").read_text())


def test_round_one_reuses_the_image_stage(tmp_path):
    ms, config, runs, run = setup(tmp_path)
    core_cli.dispatch(["image", str(config), str(ms)])
    core_cli.dispatch(["selfcal", str(config), str(ms)])
    names = runs.read_text().split()
    assert len(names) == 3  # image, round 2, final: round 1 is not made again
    assert all("round-1" not in n for n in names)
    (field,) = selfcal_summary(run)["fields"]
    one = field["rounds"][0]["image"]
    assert one["reused_from"].endswith(str(Path("image") / "TGT"))
    assert one["reused_column"] == "CORRECTED_DATA"
    assert one["column"] == "CORRECTED_DATA"  # round 1 reads it (the fused copy)
    assert one["clean"]["components"] == 12
    image = json.loads((run.path / "image" / "summary.json").read_text())
    (rec,) = image["images"]
    assert image["selfcal_attempts_before"] == 0
    assert one["files"] == rec["files"]  # every file, byte for byte

    # A selfcal rerun still takes them (the input column is a complete copy).
    core_cli.dispatch(["selfcal", str(config), str(ms), "--force"])
    assert len(runs.read_text().split()) == 5
    (field,) = selfcal_summary(run)["fields"]
    one = field["rounds"][0]["image"]
    assert one["column"] == "CORRECTED_1GC" and "reused_from" in one

    # The image stage made again after selfcal wrote CORRECTED_DATA: not taken.
    core_cli.dispatch(["image", str(config), str(ms), "--force"])
    core_cli.dispatch(["selfcal", str(config), str(ms), "--force"])
    names = runs.read_text().split()
    assert len(names) == 9
    assert any("round-1" in n for n in names[-3:])
    (field,) = selfcal_summary(run)["fields"]
    assert "reused_from" not in field["rounds"][0]["image"]


def test_round_one_images_again_when_anything_differs(tmp_path):
    # selfcal's first image has its own threshold: different arguments.
    ms, config, runs, run = setup(tmp_path, "  clean_cutoff: [0.5]\n")
    core_cli.dispatch(["image", str(config), str(ms)])
    core_cli.dispatch(["selfcal", str(config), str(ms)])
    assert len(runs.read_text().split()) == 4
    (field,) = selfcal_summary(run)["fields"]
    assert "reused_from" not in field["rounds"][0]["image"]


@pytest.mark.parametrize("recorded", [True, False])
def test_round_one_images_again_with_another_gemclean(tmp_path, recorded):
    """#674: after an upgrade, selfcal by itself took the image that the old
    release had made (the path and the arguments are the same)."""
    ms, config, runs, run = setup(tmp_path)
    core_cli.dispatch(["image", str(config), str(ms)])
    path = run.path / "image" / "summary.json"
    summary = json.loads(path.read_text())
    if recorded:
        with (tmp_path / "fake-gemclean").open("a", encoding="utf-8") as fh:
            fh.write("# another release\n")
    else:
        del summary["gemclean_sha256"]
        path.write_text(json.dumps(summary), encoding="utf-8")
    core_cli.dispatch(["selfcal", str(config), str(ms)])
    names = runs.read_text().split()
    assert len(names) == 4 and "round-1" in names[1]
    (field,) = selfcal_summary(run)["fields"]
    assert "reused_from" not in field["rounds"][0]["image"]


def test_a_changed_image_file_or_a_later_apply_is_not_taken(tmp_path):
    ms, config, runs, run = setup(tmp_path)
    core_cli.dispatch(["image", str(config), str(ms)])
    (run.path / "image" / "TGT" / "image-image.fits").write_text("edited")
    core_cli.dispatch(["selfcal", str(config), str(ms)])
    assert len(runs.read_text().split()) == 4

    (tmp_path / "b").mkdir()
    ms2, config2, runs2, run2 = setup(tmp_path / "b")
    core_cli.dispatch(["image", str(config2), str(ms2)])
    with run2.locked():
        run2.state["stages"]["apply"]["finished"] = "2999-01-01T00:00:00+00:00"
        run2.save()
    core_cli.dispatch(["selfcal", str(config2), str(ms2)])
    assert len(runs2.read_text().split()) == 4
