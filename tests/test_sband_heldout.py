# SPDX-License-Identifier: MIT
"""The S-band gate's held-out leakage row applies research/sband-gate.md 5.2's list
(amendment 3): development K, B, Kcross, Xf, Df and the scan's own phase-only G, in
both arms, with no development G. Made-up tables; the solve, the MS and CASA are
stand-ins. The list applied is checked on numbers too: a development G with unequal
X and Y amplitudes must leave no trace in the corrected visibilities."""

import json
import os
import sys
import types
from pathlib import Path

import numpy as np
import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "research/results/sband-gate/scripts"
NANT, NCHAN = 4, 8
LEAK = ["K", "B", "Gscan", "Kcross", "Xf", "Df"]


@pytest.fixture
def held(monkeypatch):
    """sg_heldout as S0, with the environment, sys.path and sys.modules put back:
    sg.py changes all three, and e2n_nash patches e2_post."""
    env, path, mods = dict(os.environ), list(sys.path), set(sys.modules)
    os.environ["SG_BLOCK"] = "S0"
    sys.path.insert(0, str(SCRIPTS))
    stale = {n: sys.modules.pop(n) for n in ("e2_post", "e2_rows_a", "e2_transfer", "ug", "sg", "sg_heldout")
             if n in sys.modules}  # fmt: skip
    try:
        import sg_heldout

        yield sg_heldout
    finally:
        for name in set(sys.modules) - mods:
            if str(getattr(sys.modules[name], "__file__", "") or "").startswith(
                str(SCRIPTS.parents[1])
            ):
                del sys.modules[name]
        sys.modules.update(stale)
        sys.path[:] = path
        os.environ.clear()
        os.environ.update(env)


def made_up():
    from rang.formats import caltable

    ants = list(range(NANT))
    freq = 1.75e9 + 1e6 * np.arange(NCHAN)
    one, full = ({"SPECTRAL_WINDOW": {"CHAN_FREQ": [f]}} for f in (freq[:1], freq))
    rng = np.random.default_rng(20261203)
    g = np.ones((1, NANT, 1, 2), complex)
    g[..., 0], g[..., 1] = 1.3, 0.7  # development G: X and Y amplitudes differ
    b = 1 + 0.1 * rng.standard_normal((1, NANT, NCHAN, 2)) + 0j
    p = np.exp(1j * rng.uniform(-1, 1, (1, NANT, 1, 2)))
    k = np.zeros((1, NANT, 1, 2))
    tabs = {"G": caltable.from_gains("G", [0.0], ants, g, subtables=one),
            "B": caltable.from_gains("B", [0.0], ants, b, subtables=full),
            "K": caltable.from_gains("K", [0.0], ants, k, subtables=one),
            "Gscan": caltable.from_gains("G", [0.0], ants, p, subtables=one)}  # fmt: skip
    return freq, tabs


def test_rang_arm_applies_the_notes_list(held, monkeypatch, tmp_path):
    import e2_transfer as T
    from rang import cal_apply, cal_chain, core_chunks
    from rang.formats import caltable

    freq, tabs = made_up()
    tabs.update({n: object() for n in ("Kcross", "Xf", "Df")})
    got = {}
    spec = {"preapply": ["K", "G", "B"], "interp": ["linear"] * 3, "type": "Gpol"}
    cfg = {"calibrate": {"casa_phase_weights": True}}
    monkeypatch.setattr(held, "restore", lambda ms: 0)
    monkeypatch.setattr(
        held, "terms", lambda ms, r: (cfg, {}, {"Gpol": spec, "G": spec})
    )
    monkeypatch.setattr(held, "dev_refant", lambda r: ["m000"])
    monkeypatch.setattr(held, "image", lambda *a: 0)
    monkeypatch.setattr(held.ug, "field_id", lambda ms, name: 0)
    monkeypatch.setattr(held.ug, "rang_run", lambda r: Path(r))
    monkeypatch.setattr(held.ug, "write", lambda path, rec: got.update(record=rec))
    monkeypatch.setattr(
        core_chunks, "budget", lambda c, i: types.SimpleNamespace(chain=lambda: None)
    )
    monkeypatch.setattr(caltable, "read", lambda path: tabs[Path(path).name])
    monkeypatch.setattr(caltable, "write", lambda table, path: None)

    def solve(ms, term, fid, entries, common):
        got["preapply"] = list(term["preapply"])
        got["interp"] = list(term["interp"])
        return tabs["Gscan"], {}

    monkeypatch.setattr(cal_chain, "_solve_pol", solve)
    monkeypatch.setattr(
        T,
        "apply",
        lambda ms, t, names, fid, scan, rec: got.update(names=list(names), tables=t),
    )
    assert held.rang("ms", "r", tmp_path, "1", "leak18p") == 0
    assert got["preapply"] == ["K", "B"] and got["interp"] == ["linear"] * 2
    assert got["names"] == LEAK and got["record"]["tables"] == LEAK

    # what those names do to visibilities corrupted by K, B and the scan's G only
    pairs = [(p, q) for p in range(NANT) for q in range(p + 1, NANT)]
    a1, a2 = (np.array(x) for x in zip(*pairs))
    sky = np.zeros((len(pairs), NCHAN, 4), np.complex64)
    sky[..., 0] = sky[..., 3] = 1.0  # unpolarised
    flag, time = np.zeros(sky.shape, bool), np.zeros(len(pairs))
    diagonal = [n for n in got["names"] if n not in ("Kcross", "Xf", "Df")]
    raw, _ = cal_apply.apply(sky, flag, time, a1, a2, freq,
                             [tabs[n] for n in ("K", "B", "Gscan")], direction="corrupt")  # fmt: skip
    out, _ = cal_apply.apply(
        raw, flag, time, a1, a2, freq, [got["tables"][n] for n in diagonal]
    )
    q_over_i = np.abs((out[..., 0] - out[..., 3]) / (out[..., 0] + out[..., 3]))
    assert q_over_i.max() < 1e-5


@pytest.mark.parametrize(
    "case,pre,applied",
    [("leak18p", ["K", "B"], LEAK),
     ("leak18ap", ["K"], ["K", "Gscan", "B", "Kcross", "Xf", "Df"]),
     ("flux", ["K", "G", "B"], ["K", "G", "B", "Gscan"]),
     ("flux0", None, ["K", "G", "B"])],
)  # fmt: skip
def test_casa_arm_applies_the_same_list(
    held, monkeypatch, tmp_path, case, pre, applied
):
    def docker(rh, image, mounts, script, label, threads=8):
        calls = json.loads((tmp_path / f"{label}-spec.json").read_text())
        (tmp_path / f"{label}-tasks.json").write_text(
            json.dumps([{"task": c["task"], "error": None} for c in calls])
        )
        return 0

    monkeypatch.setattr(held, "restore", lambda ms: 0)
    monkeypatch.setattr(held, "dev_refant", lambda r: ["m000"])
    monkeypatch.setattr(held, "image", lambda *a: 0)
    monkeypatch.setattr(held, "column_i", lambda ms, scan: {"s": np.zeros(1)})
    monkeypatch.setattr(held.P, "docker", docker)
    assert held.casa(tmp_path / "x.ms", "r", tmp_path, "1", case) == 0
    calls = json.loads((tmp_path / f"casa-1-{case}-spec.json").read_text())

    def names(paths):
        return ["Gscan" if n.endswith("Gscan") else n.rsplit("/", 1)[1] for n in paths]

    assert names(calls[-1]["args"]["gaintable"]) == applied
    assert len(calls[-1]["args"]["interp"]) == len(applied)
    if pre is None:
        assert [c["task"] for c in calls] == ["applycal"]
    else:
        assert names(calls[0]["args"]["gaintable"]) == pre
