# SPDX-License-Identifier: MIT
"""Issue #541 (research/major-single-541.md): GeMClean's
`-major-iteration-mode single`, radler's `kNormal`. Every major iteration
ends after its first minor loop (no continued loop inside the automatic
mask); `dual` stays the default, byte for byte; `full` is refused."""

import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest
from snel import core_ms_write

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "sm", ROOT / "tests/test_gemclean_start_model.py"
)
sm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sm)

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)

MASK = ["-auto-mask", "5", "-auto-threshold", "1"]


def _cycles(prefix):
    text = Path(f"{prefix}-mask.json").read_text(encoding="utf-8")
    return json.loads(text)["auto"][0]["cycles"]


def _hashes(prefix):
    folder = Path(prefix).parent
    return {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.iterdir())
        if p.suffix == ".fits" or p.name.endswith("-mask.json")
    }


@pytest.fixture(scope="module")
def ms(tmp_path_factory):
    sm.det._gemclean()
    return sm.det.make_ms(tmp_path_factory.mktemp("major-541") / "x.ms")


@pytest.mark.parametrize("path", [[], ["-multiscale"], sm.PATH])
def test_single_never_continues_and_dual_is_the_default(ms, path):
    tag = {0: "hogbom", 1: "multiscale"}.get(len(path), "joined")
    runs = {}
    for mode in ("none", "dual", "single"):
        prefix = ms.parent / f"{tag}-{mode}" / "img"
        extra = [] if mode == "none" else ["-major-iteration-mode", mode]
        sm._run(ms, prefix, *path, *MASK, *extra)
        runs[mode] = prefix
    dual = _cycles(runs["dual"])
    single = _cycles(runs["single"])
    # dual continues at least once (phase 1 or the finishing iteration)
    assert any(c["continued_gain"] is not None for c in dual)
    assert all(c["continued_gain"] is None for c in single)
    assert any(c["phase2"] for c in single)
    # the default is dual, every file the same
    none = _hashes(runs["none"])
    assert none == _hashes(runs["dual"])
    assert _hashes(runs["single"]) != none


@pytest.mark.parametrize("mode, level", [("dual", "0.405"), ("single", "0.300")])
@pytest.mark.parametrize(
    "route, options",
    [
        ("legacy", ["-channels-out", "2", "-join-channels", "-no-fast-subminor"]),
        ("fast", ["-channels-out", "2", "-join-channels", "-fast-subminor"]),
        ("multiscale", sm.PATH),
    ],
)
def test_absolute_threshold_after_mask_without_continuation(
    ms, mode, level, route, options
):
    # #675: dual reaches mgain as it finishes the mask on this sky.
    # Single never continues. Both must switch at the next major iteration.
    args = [
        *options, "-major-iteration-mode", mode, "-abs-auto-mask", level,
        *sm.DEEP, "-auto-mask-nmiter", "20", "-save-masks",
    ]  # fmt: skip
    prefix = ms.parent / f"{mode}-{route}" / "img"
    sm._run(ms, prefix, *args)
    cycles = _cycles(prefix)
    first = next(i for i, c in enumerate(cycles) if c["phase2"])
    finishing = cycles[first - 1]
    assert finishing["continued_gain"] is None
    if mode == "dual":
        assert finishing["achieved"] >= 0.8
    assert sm._report(prefix)["run"]["stop"] == "Threshold"
    inside = sm._masks(prefix)[0].any(axis=0)
    assert np.abs(sm._fits(prefix, "MFS-residual")[inside]).max() <= 0.002
    assert all(c["threshold"] == 0.002 for c in cycles[first:])

    # With -auto-threshold the old code already switched. At 0.01 sigma
    # the absolute floor wins throughout, so all FITS and the mask log agree.
    control = ms.parent / f"{mode}-{route}-control" / "img"
    sm._run(ms, control, *args, "-auto-threshold", "0.01")
    assert _hashes(prefix) == _hashes(control)


def test_mask_switch_preserves_the_major_cycle_budget(ms):
    # #675: with only the default two masked cycles this one-channel
    # clean should run out of cycles at the new target, not claim success.
    prefix = ms.parent / "limited" / "img"
    sm._run(ms, prefix, "-abs-auto-mask", "0.405", *sm.DEEP, "-save-masks")
    masked = [c for c in _cycles(prefix) if c["phase2"]]
    assert [c["threshold"] for c in masked] == [0.002, 0.002]
    assert sm._report(prefix)["run"]["stop"] == "CycleBudget"
    inside = sm._masks(prefix)[0][0]
    assert 0.002 < np.abs(sm._fits(prefix, "residual")[inside]).max() < 0.405


def test_full_is_refused(ms):
    text = sm._run(
        ms, ms.parent / "full" / "img", *MASK, "-major-iteration-mode", "full", expect=2
    )
    assert "-major-iteration-mode full is not implemented" in text


@pytest.mark.parametrize("path", [[], sm.PATH[1:]])
def test_fast_subminor_is_opt_in_and_changes_the_picks(ms, path):
    """`-fast-subminor` (radler's sub-minor loop, research/major-single-541.md
    sections 6-7): off and `-no-fast-subminor` are the default byte for
    byte; on, the picks come from the sub-minor set (no lazy corrections are
    gathered) and every pick lies inside the mask. On this small sky the
    picks happen to be the same; the cut is the comparison."""
    tag = "joined" if path else "plain"
    runs = {}
    for name, extra in (
        ("default", []),
        ("no", ["-no-fast-subminor"]),
        ("fast", ["-fast-subminor"]),
    ):
        prefix = ms.parent / f"fsm-{tag}-{name}" / "img"
        sm._run(ms, prefix, *path, *MASK, "-major-iteration-mode", "single", *extra)
        runs[name] = prefix
    assert _hashes(runs["default"]) == _hashes(runs["no"])

    def run(name):
        text = Path(f"{runs[name]}-report.json").read_text(encoding="utf-8")
        return json.loads(text)["run"]

    if not path:
        assert run("default")["correction_terms"] > 0
        assert run("fast")["correction_terms"] == 0
    record = json.loads(Path(f"{runs['fast']}-mask.json").read_text(encoding="utf-8"))
    assert record["auto"][0]["outside_picks"] == 0


def test_fast_subminor_refusals(ms):
    text = sm._run(
        ms, ms.parent / "fsm-ms" / "img", "-multiscale", "-fast-subminor", expect=2
    )
    assert "-fast-subminor is for the Högbom loop" in text
