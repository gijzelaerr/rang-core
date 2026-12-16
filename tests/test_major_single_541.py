# SPDX-License-Identifier: MIT
"""Issue #541 (research/major-single-541.md): GeMClean's
`-major-iteration-mode single`, radler's `kNormal`. Every major iteration
ends after its first minor loop (no continued loop inside the automatic
mask); `dual` stays the default, byte for byte; `full` is refused."""

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest
from rang import core_ms_write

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


def test_full_is_refused(ms):
    text = sm._run(
        ms, ms.parent / "full" / "img", *MASK, "-major-iteration-mode", "full", expect=2
    )
    assert "-major-iteration-mode full is not implemented" in text
