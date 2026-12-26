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
from snel import core_cli, core_ms_write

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


def _mask(prefix):
    text = Path(f"{prefix}-mask.json").read_text(encoding="utf-8")
    return json.loads(text)["auto"][0]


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
    dual = _mask(runs["dual"])["cycles"]
    single = _mask(runs["single"])["cycles"]
    assert _mask(runs["none"])["auto_mask_nmiter"] == (
        2 if "-multiscale" in path else 12
    )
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
    cycles = _mask(prefix)["cycles"]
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


@pytest.mark.parametrize("options", [["-no-fast-subminor"], ["-auto-mask-nmiter", "2"]])
def test_mask_switch_preserves_the_major_cycle_budget(ms, options):
    # #675: with only two masked cycles this one-channel
    # clean should run out of cycles at the new target, not claim success.
    prefix = ms.parent / f"limited{options[0]}" / "img"
    sm._run(ms, prefix, *options, "-abs-auto-mask", "0.405", *sm.DEEP, "-save-masks")
    masked = [c for c in _mask(prefix)["cycles"] if c["phase2"]]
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
def test_fast_subminor_default_and_legacy_opt_out(ms, path):
    """Check the selected loop independently of the depth in the mask report.
    Only the full pixel search gathers lazy corrections on this sky."""
    tag = "joined" if path else "plain"
    runs = {}
    for name, extra in (
        ("default", []),
        ("no", ["-no-fast-subminor"]),
        ("fast", ["-fast-subminor", "-auto-mask-nmiter", "12"]),
        ("legacy", ["-no-fast-subminor", "-auto-mask-nmiter", "2"]),
    ):
        prefix = ms.parent / f"fsm-{tag}-{name}" / "img"
        sm._run(ms, prefix, *path, *MASK, "-major-iteration-mode", "single", *extra)
        runs[name] = prefix
    for name, reference, depth in [("default", "fast", 12), ("no", "legacy", 2)]:
        hashes = _hashes(runs[name])
        assert "img-image.fits" in hashes or "img-MFS-image.fits" in hashes
        assert hashes == _hashes(runs[reference])
        mask = _mask(runs[name])
        assert mask["auto_mask_nmiter"] == depth
        assert mask["outside_picks"] == 0
    assert sm._report(runs["no"])["run"]["correction_terms"] > 0
    assert sm._report(runs["default"])["run"]["correction_terms"] == 0


def test_fast_subminor_refusals(ms):
    text = sm._run(
        ms, ms.parent / "fsm-ms" / "img", "-multiscale", "-fast-subminor", expect=2
    )
    assert "-fast-subminor is for the Högbom loop" in text


@pytest.mark.parametrize(
    "command, option, depth, fast",
    [
        ("run", "", 12, True),
        ("image", "", 12, True),
        ("run", "fast_subminor: false", 2, False),
        ("image", "auto_mask_nmiter: 2", 2, True),
    ],
)
def test_pipeline_hogbom_defaults(tmp_path, command, option, depth, fast):
    ms = sm.det.make_ms(tmp_path / "x.ms")
    config = tmp_path / "config.yaml"
    config.write_text(
        "version: 1\nfields: {target: [TGT]}\nrun: {stages: [image]}\n"
        "image:\n  size: 128\n  scale: 30asec\n  threads: 2\n  niter: 20000\n"
        f"  mgain: 0.8\n  auto_mask: 5\n  auto_threshold: 1\n  {option}\n",
        encoding="utf-8",
    )
    core_cli.dispatch([command, str(config), str(ms)])
    prefix = tmp_path / "x.ms.snel-run" / "image" / "TGT" / "image"
    assert _mask(prefix)["auto_mask_nmiter"] == depth
    assert (sm._report(prefix)["run"]["correction_terms"] == 0) == fast
