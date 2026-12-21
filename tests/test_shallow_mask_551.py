# SPDX-License-Identifier: MIT
"""Issue #551 (research/shallow-mask-551.md): `selfcal.cleanmask_shallow`, a
shallow clean without the breizorro mask (gemclean `-auto-mask s
-fits-mask-after-auto`) before the deep clean inside it; off by default.
"""

import importlib.util
import json
import textwrap
from pathlib import Path

from snel import core_cli, core_config

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("test_mask", ROOT / "tests/test_mask.py")
tm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tm)
c5b = tm.c5b

BASE = """\
    version: 1
    image: {size: 64, scale: 2asec, mgain: 0.9}
    """


def test_off_leaves_the_hash_and_the_arguments():
    plain, errors = c5b._resolved(
        BASE + "selfcal: {rounds: 2, cleanmask_method: [none, breizorro]}\n"
    )
    assert errors == []
    assert plain["selfcal"]["cleanmask_shallow"] == []
    stripped = {**plain, "selfcal": dict(plain["selfcal"])}
    del stripped["selfcal"]["cleanmask_shallow"]
    for stage in ("selfcal", "image"):
        assert core_config.stage_hash(plain, stage) == core_config.stage_hash(
            stripped, stage
        )
    for k in (1, 2, 3):
        assert "-fits-mask-after-auto" not in c5b.argv_of(plain, k)


def test_breizorro_images_take_the_shallow_stop():
    config, errors = c5b._resolved(
        BASE + "selfcal: {rounds: 2, cleanmask_method: [none, breizorro], "
        "cleanmask_shallow: [4], clean_cutoff: [1]}\n"
    )
    assert errors == []
    assert core_config.refusals(config, ["image", "selfcal"]) == []
    one, two, final = (c5b.argv_of(config, k) for k in (1, 2, 3))
    assert "-auto-mask" not in one and "-fits-mask-after-auto" not in one
    for argv in (two, final):
        assert argv[argv.index("-auto-mask") + 1] == "4.0"
        assert "-fits-mask-after-auto" in argv
    on = core_config.stage_hash(config, "selfcal")
    config["selfcal"]["cleanmask_shallow"] = []
    assert core_config.stage_hash(config, "selfcal") != on


def test_refusals():
    def refused(text):
        config, errors = c5b._resolved(BASE + text)
        assert errors == []
        return [r.path for r in core_config.refusals(config, ["image", "selfcal"])]

    # Read only for breizorro images.
    got = refused("selfcal: {rounds: 2, cleanmask_shallow: [4]}\n")
    assert "selfcal.cleanmask_shallow" in got
    # The shallow stop must sit above the cut-off, as an automatic mask.
    got = refused(
        "selfcal: {rounds: 2, cleanmask_method: [none, breizorro], "
        "cleanmask_shallow: [4], clean_cutoff: [5]}\n"
    )
    assert "selfcal.clean_cutoff" in got


def test_the_stage_passes_the_shallow_stop(tmp_path):
    ms, _, _ = c5b.c5.make_ms(tmp_path / "x.ms", "pa")
    gem = tm._real_image_gemclean(tmp_path)
    config = tmp_path / "config.yaml"
    config.write_text(
        textwrap.dedent(
            f"""\
            version: 1
            fields: {{target: [TGT]}}
            image: {{gemclean: '{gem.as_posix()}', size: 32, scale: 2asec, mgain: 0.9}}
            selfcal:
              rounds: 2
              terms: [{{type: Sp, solint: 3}}, {{type: Sa, solint: 3}}]
              refant: m001
              input_column: DATA
              cleanmask_method: [wsclean, breizorro]
              cleanmask_thr: [10, 5]
              cleanmask_shallow: [4]
              cleanmask_boxsize: 8
            """
        ),
        encoding="utf-8",
        newline="\n",
    )
    core_cli.dispatch(["selfcal", str(config), str(ms)])
    run = Path(str(ms) + ".snel-run")
    summary = json.loads((run / "selfcal" / "summary.json").read_text(encoding="utf-8"))
    (field,) = summary["fields"]
    one, two = (r["image"] for r in field["rounds"])
    final = field["final_image"]
    assert "-fits-mask-after-auto" not in one["argv"]
    for image in (two, final):
        argv = image["argv"]
        assert argv[argv.index("-fits-mask") + 1] == image["fits_mask"]
        assert argv[argv.index("-auto-mask") + 1] == "4.0"
        assert "-fits-mask-after-auto" in argv
        assert image["auto_mask"] == 4.0
