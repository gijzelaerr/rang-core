# SPDX-License-Identifier: MIT
"""Gate 3c's dirty rows after #437 (research/g3c-small-inversion.md section 7,
post hoc 2026-12-09): WSClean's dirty call in the UHF and S-band gates gets
-no-min-grid-resolution (the clean call does not); the dirty tolerance is the
frozen 1e-6 when GeMClean runs at 1e-6 and the 1e-4 floor otherwise; the gate 3c
rerun's dirty arms run both imagers at 1e-6. Containers and the scorer are
stubbed."""

import importlib.util
import json
import os
import sys
import types
from pathlib import Path

import pytest

RES = Path(__file__).resolve().parents[1] / "research/results"
SG = RES / "sband-gate/scripts"
G3R = RES / "gate3c-rerun/g3r.py"
GEM = ["gemclean", "-name", "/x/image", "-size", "6144", "6144", "-scale", "1asec",
       "-niter", "100000", "-wgridder-accuracy", "0.0001", "-unit-weights",
       "-j", "8", "/x/a.ms"]  # fmt: skip


@pytest.fixture
def scripts():
    env, path, mods = dict(os.environ), list(sys.path), set(sys.modules)
    os.environ["SG_BLOCK"] = "S0"
    sys.path[:0] = [str(SG)]
    stale = {
        n: sys.modules.pop(n)
        for n in ("e2_post", "ug", "sg", "e2_score3c_a")
        if n in sys.modules
    }
    try:
        yield
    finally:
        for name in set(sys.modules) - mods:
            if str(getattr(sys.modules[name], "__file__", "") or "").startswith(
                str(RES)
            ):
                del sys.modules[name]
        sys.modules.pop("g3r_under_test", None)
        sys.modules.update(stale)
        sys.path[:] = path
        os.environ.clear()
        os.environ.update(env)


def summary(r, arm, gem):
    d = Path(r) / arm / "rang-run" / "image"
    d.mkdir(parents=True)
    entry = {"argv": gem, "field": "A3528S", "field_id": 4}
    (d / "summary.json").write_text(json.dumps({"images": [entry]}))


@pytest.mark.parametrize(
    "reason, cap, depth",
    [
        ("Components", True, False),
        ("MajorCycles", False, True),
        ("CycleBudget", False, True),
        ("Threshold", False, False),
    ],
)
def test_gate3c_component_cap_and_depth_are_distinct(
    scripts, tmp_path, reason, cap, depth
):
    spec = importlib.util.spec_from_file_location(
        "e3c", RES / "gate3c-e2n/scripts/e3c.py"
    )
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    log = tmp_path / "gemclean.log"
    line = f"joined: 12 components, 3 major cycles, 0 resyncs, stop {reason}; Q/Q0 1e-3"
    if cap or depth:
        line += "; residual_peak_abs 5e-2 Jy, target_threshold 1e-3 Jy"
    log.write_text(line + "\n", encoding="utf-8")
    rec = gate._stop(log, False)
    assert rec["cap_bound"] is cap
    assert rec["depth_confound"] is depth
    assert rec["q_over_q0"] == 0.001
    if cap or depth:
        assert rec["residual_peak_abs"] == 0.05
        assert rec["target_threshold"] == 0.001


def test_ug_dirty_call_has_no_min_grid_resolution(scripts, tmp_path, monkeypatch):
    import sg

    ug = sg.ug
    summary(tmp_path, "c3", GEM)
    calls = []
    monkeypatch.setattr(ug.P, "ms_columns", lambda ms: ["UG_WEIGHT"])
    monkeypatch.setattr(
        ug.P, "docker", lambda r, img, m, script, label, t: calls.append(script) or 0
    )
    for kind in ("dirty", "clean"):
        assert ug.ws3c(tmp_path / "a.ms", tmp_path, kind) == 0
    dirty, clean = (c.split() for c in calls)
    assert dirty[-2:] == ["-no-min-grid-resolution", "/c/a.ms"]
    assert dirty[dirty.index("-wgridder-accuracy") + 1] == "0.0001"
    assert "-no-min-grid-resolution" not in clean


def test_ug_dirty_tolerance(scripts, tmp_path, monkeypatch):
    import sg

    ug = sg.ug
    assert ug.dirty_tolerance(GEM) == ug.DIRTY_TOL_FLOOR == 5e-5
    assert ug.dirty_tolerance([*GEM[:11], "1e-06", *GEM[12:]]) == 1e-6
    summary(tmp_path, "c3", GEM)
    seen = {}

    def main(rdir, odir, out):
        seen["tol"] = mod.DIRTY_TOL
        Path(out).write_text(json.dumps({"dirty": {"max_over_peak": 2e-5}}))
        return 0

    mod = types.SimpleNamespace(DIRTY_TOL=1e-6, RADIUS_DEG=1.0, main=main)
    monkeypatch.setattr(ug, "scorer", lambda: mod)
    assert ug.score3c(tmp_path / "a.ms", tmp_path) == 0
    g = json.loads((tmp_path / "g3c.json").read_text())
    assert seen["tol"] == 5e-5 and g["dirty"]["met_at_1e-6"] is False


def load_g3r():
    spec = importlib.util.spec_from_file_location("g3r_under_test", G3R)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["g3r_under_test"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_g3r_dirty_arms_at_1e6(scripts, tmp_path, monkeypatch):
    g3r = load_g3r()
    summary(tmp_path, "c3", GEM)
    _s, _e, gem, _n = g3r.arm_argv(tmp_path, "n-dirty", tmp_path / "a.ms")
    assert gem[gem.index("-wgridder-accuracy") + 1] == "1e-6"
    _s, _e, gem, _n = g3r.arm_argv(tmp_path, "n-clean", tmp_path / "a.ms")
    assert gem[gem.index("-wgridder-accuracy") + 1] == "0.0001"
    calls = []
    monkeypatch.setattr(g3r.P, "ms_columns", lambda ms: ["G3R_WEIGHT"])
    monkeypatch.setattr(
        g3r.P, "docker", lambda r, img, m, script, label, t: calls.append(script) or 0
    )
    monkeypatch.setattr(g3r.subprocess, "run", lambda *a, **k: None)
    for arm, kind in (("n", "dirty"), ("n", "clean"), ("c3", "dirty")):
        assert g3r.wsclean(tmp_path / "a.ms", tmp_path, arm, kind, "4") == 0
    acc = [c.split()[c.split().index("-wgridder-accuracy") + 1] for c in calls]
    assert acc == ["1e-6", "0.0001", "0.0001"]
    assert all("-no-min-grid-resolution" in c.split() for c in calls)


def test_g3r_score_tolerance_follows_accuracy(scripts, tmp_path, monkeypatch):
    g3r = load_g3r()
    summary(tmp_path, "c3", GEM)
    summary(tmp_path, "n-dirty", [*GEM[:11], "1e-6", *GEM[12:]])
    seen = []

    def main(r_arm, oracle, out, *flags):
        seen.append(fake.DIRTY_TOL)
        Path(out).write_text(json.dumps({"dirty": {"max_over_peak": 3e-7}}))
        return 0

    fake = types.ModuleType("e2_score3c_a")
    fake.DIRTY_TOL, fake.main = 1e-6, main
    monkeypatch.setitem(sys.modules, "e2_score3c_a", fake)
    for arm in ("c3", "n-dirty"):
        out = tmp_path / f"{arm}.json"
        assert g3r.score(tmp_path / arm, tmp_path / "ws", out, "--dirty-only") == 0
        assert json.loads(out.read_text())["dirty"]["met_at_1e-6"] is True
    assert seen == [5e-5, 1e-6]
