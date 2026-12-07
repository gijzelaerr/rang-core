# SPDX-License-Identifier: MIT
"""F8's arms A (set pooling) and C (capacity): research/f8-flagger.md, section 3.

The invariance tests: G-perm exactly through the pooling and the whole path, the
leave-self-out rule, and the k = 1 move of the pooled embedding against the
array size (the note's expectation, 1/(n - 1) of phi's spread for a mean, against
1/sqrt(n) for a median normalised by its own spread)."""

import numpy as np
import pytest
from rang import f5flag as f5
from rang import f5net, f8net

from tests.test_f4_flag import synthetic


def _phi(nant, nt=4, nf=16, seed=0):
    p, q = np.triu_indices(nant, 1)
    rng = np.random.default_rng(seed)
    phi = rng.normal(0, 1, (len(p), f8net.EMBED, nt, nf)).astype(np.float32)
    elig = rng.random((len(p), nt, nf)) > 0.1
    return phi, p.astype(np.int64), q.astype(np.int64), elig


def test_weight_counts():
    assert f5net.weight_count(33, True) == 3201
    assert f5net.weight_count(33, True, 12) == 6961
    assert f8net.encoder_weight_count() == 17 * 8 + 8 + 2 * (9 * 64 + 8)
    assert f8net.weight_count() == f8net.encoder_weight_count() + 3201
    assert f8net.HEAD_INPUTS == 33 and len(f8net.PER_BASELINE) == 17


def test_hidden_default_is_f7s_network():
    a = f5net.init_arrays(0, 33, True)
    b = f5net.init_arrays(0, 33, True, 8)
    for (w1, b1), (w2, b2) in zip(a, b, strict=True):
        assert np.array_equal(w1, w2) and np.array_equal(b1, b2)
    flat = f5net.flat_from_arrays(f5net.init_arrays(1, 33, True, 12))
    assert flat.size == 6961
    back = f5net.arrays_from_flat(flat, 33, True, 12)
    assert np.array_equal(f5net.flat_from_arrays(back), flat)
    with pytest.raises(ValueError):
        f5net.arrays_from_flat(flat, 33, True)


def test_pool_leaves_the_baseline_itself_out():
    phi, p, q, elig = _phi(6)
    elig[:] = True
    h = f8net.pool_numpy(phi, p, q, elig, 6)
    e = f8net.EMBED
    for b in range(len(p)):
        mine = [k for k in range(len(p)) if k != b and p[b] in (p[k], q[k])]
        mp = phi[mine].astype(np.float64).mean(0)
        theirs = [k for k in range(len(p)) if k != b and q[b] in (p[k], q[k])]
        mq = phi[theirs].astype(np.float64).mean(0)
        np.testing.assert_allclose(h[b, e : 2 * e], mp + mq, rtol=1e-5, atol=1e-6)
        np.testing.assert_allclose(h[b, 2 * e : 3 * e], np.abs(mp - mq), atol=1e-5)
        np.testing.assert_allclose(h[b, 3 * e : 4 * e], phi.mean(0), atol=1e-5)
        np.testing.assert_allclose(h[b, 4 * e], 2 / np.sqrt(4), rtol=1e-6)
    # changing phi on baseline b changes neither m_p, m_q nor the counts that
    # b's own head input reads (the array mean M includes b by design)
    phi2 = phi.copy()
    phi2[3] += 100.0
    h2 = f8net.pool_numpy(phi2, p, q, elig, 6)
    np.testing.assert_array_equal(h2[3, e : 3 * e], h[3, e : 3 * e])
    np.testing.assert_array_equal(h2[3, 4 * e], h[3, 4 * e])


def test_pool_is_permutation_invariant_exactly():
    phi, p, q, elig = _phi(9, seed=4)
    h = f8net.pool_numpy(phi, p, q, elig, 9)
    rng = np.random.default_rng(20265201)
    perm = rng.permutation(9)
    order = rng.permutation(len(p))  # baselines reordered as well
    h2 = f8net.pool_numpy(phi[order], perm[p][order], perm[q][order], elig[order], 9)
    np.testing.assert_allclose(h2, h[order], rtol=0, atol=2e-6)
    assert np.max(np.abs(h2 - h[order])) <= 2e-6


@pytest.mark.parametrize("nant", [16, 29, 58])
def test_k1_move_of_the_pool_scales_as_one_over_n(nant):
    """Dropping one antenna moves m_p + m_q on the remaining baselines by about
    sqrt(2) * spread / (n - 2) of phi (noise phi, every cell eligible), far
    below the 1/sqrt(n) move of a median standardised by its own spread."""
    phi, p, q, elig = _phi(nant, nt=2, nf=8, seed=nant)
    elig[:] = True
    e = f8net.EMBED
    full = f8net.pool_numpy(phi, p, q, elig, nant)
    j = nant - 1
    keep = (p != j) & (q != j)
    sub = f8net.pool_numpy(phi[keep], p[keep], q[keep], elig[keep], nant)
    move = np.sqrt(np.mean((sub[:, e : 2 * e] - full[keep, e : 2 * e]) ** 2))
    expect = np.sqrt(2.0) / (nant - 2)
    assert 0.6 * expect <= move <= 1.6 * expect
    assert move < 0.5 / np.sqrt(nant - 1)


def _scan(nant=7):
    return synthetic(nant=nant, nt=6, nc=64, phases=True)


def _flagged(scan):
    return scan["input_flags"].any(-1)


def _exports(tmp_path, torch):
    enc = f8net.build_encoder(seed=3)
    head = f5net.build(f8net.HEAD_INPUTS, True, seed=4)
    hdr = {"note": "test"}
    f8net.export_encoder(enc, tmp_path / "enc.onnx", hdr)
    f5net.export_onnx_nchw(head, tmp_path / "head.onnx", hdr)
    return (
        enc,
        head,
        f8net.graph(tmp_path / "enc.onnx"),
        f8net.graph(tmp_path / "head.onnx"),
    )


def test_setpool_path_is_invariant_to_relabelling(tmp_path):
    torch = pytest.importorskip("torch")
    pytest.importorskip("onnx")
    scan = _scan()
    fl = _flagged(scan)
    _, _, enc, head = _exports(tmp_path, torch)
    z0 = f8net.setpool_logits(scan, fl, enc, head, level=70, degree=1)
    assert z0.shape == fl.shape and np.isfinite(z0).all()
    for seed in (20265201, 20265202, 20265203):
        s2, _ = f5.relabel(scan, seed)
        z = f8net.setpool_logits(s2, fl, enc, head, level=70, degree=1)
        assert np.max(np.abs(z - z0)) <= 1e-4  # F5's G-perm bar


def test_setpool_torch_matches_the_interpreter_path(tmp_path):
    torch = pytest.importorskip("torch")
    pytest.importorskip("onnx")
    from rang import f3flag as f3

    scan = _scan()
    fl = _flagged(scan)
    encm, headm, enc, head = _exports(tmp_path, torch)
    ref = f8net.setpool_logits(scan, fl, enc, head, level=70, degree=1, chunk=5)
    ix, elig = f8net._cells(scan, fl)
    nbl = len(ix["ubl"])
    x = f5.rust_features(scan, fl, np.arange(nbl, dtype=np.uint32), 70, 1)
    u = torch.from_numpy(
        np.ascontiguousarray(x[..., list(f8net.PER_BASELINE)].transpose(0, 3, 1, 2))
    )
    with torch.no_grad():
        z = f8net.setpool_forward(
            encm.eval(),
            headm.eval(),
            u,
            torch.as_tensor(np.asarray(ix["ant1"], np.int64)),
            torch.as_tensor(np.asarray(ix["ant2"], np.int64)),
            torch.from_numpy(elig.astype(np.float32)),
            int(scan["nant"]),
        ).numpy()
    got = np.ascontiguousarray(z[ix["bl"], ix["t"]])
    assert f3.index(scan)["nt"] == x.shape[1]
    np.testing.assert_allclose(got, ref, rtol=0, atol=1e-4)


def test_capacity_arm_through_the_interpreter_matches_pytorch(tmp_path):
    torch = pytest.importorskip("torch")
    pytest.importorskip("onnx")
    scan = _scan()
    fl = _flagged(scan)
    net = f5net.build(33, True, seed=5, hidden=12)
    f5net.export_onnx_nchw(net, tmp_path / "c.onnx", {"note": "test"})
    ref = f8net.interp_logits(
        scan, fl, f8net.graph(tmp_path / "c.onnx"), 70, 1, chunk=4
    )
    ix, _ = f8net._cells(scan, fl)
    x = f5.rust_features(scan, fl, np.arange(len(ix["ubl"]), dtype=np.uint32), 70, 1)
    with torch.no_grad():
        z = net.eval()(torch.from_numpy(x)).numpy()
    np.testing.assert_allclose(z[ix["bl"], ix["t"]], ref, rtol=0, atol=1e-4)
    # with 8 channels the interpreter path is the hand-written kernel's network
    w = f5net.flat_from_arrays(f5net.init_arrays(6, 33, True))
    net8 = f5net.build(33, True, f5net.arrays_from_flat(w, 33, True))
    f5net.export_onnx_nchw(net8, tmp_path / "c8.onnx", {"note": "test"})
    z8 = f8net.interp_logits(scan, fl, f8net.graph(tmp_path / "c8.onnx"), 70, 1)
    k8 = f5.rust_logits(scan, fl, w, 70, 1)
    assert np.quantile(np.abs(z8 - k8), 0.999) <= 1e-4


def _run(args):
    import subprocess
    import sys

    subprocess.run([sys.executable, *args], check=True, capture_output=True)


def test_trainer_hidden_and_pairs_smoke(tmp_path):
    pytest.importorskip("torch")
    from pathlib import Path

    rng = np.random.default_rng(0)
    for role in ("train", "validation"):
        d = tmp_path / "shards" / role
        d.mkdir(parents=True)
        for kind in ("real", "sim"):
            x = rng.normal(0, 1, (4, 3, 256, 33)).astype(np.float16)
            y = (rng.random((4, 3, 256)) < 0.1).astype(np.int8)
            np.savez(d / f"{kind}.npz", x=x, y=y, kind=kind)
    tw = tmp_path / "shards" / "train-twins"
    tw.mkdir()
    x2 = rng.normal(0, 1, (4, 3, 256, 33)).astype(np.float16)
    np.savez(tw / "real.npz", x=x2, keep=np.array([True, True, False, True]))
    script = str(Path(__file__).resolve().parents[1] / "examples" / "f5_train.py")
    opts = ["--seed", "1", "--steps", "30", "--device", "cpu"]
    _run(
        [script, str(tmp_path / "shards"), str(tmp_path / "c"), *opts, "--hidden", "12"]
    )
    _run([script, str(tmp_path / "shards"), str(tmp_path / "p"), *opts, "--pairs"])
    _run([script, str(tmp_path / "shards"), str(tmp_path / "q"), *opts, "--pairs"])
    assert np.load(tmp_path / "c" / "weights.npz")["flat"].size == 6961
    wp = np.load(tmp_path / "p" / "weights.npz")["flat"]
    assert wp.size == 3201
    assert np.array_equal(wp, np.load(tmp_path / "q" / "weights.npz")["flat"])


def test_setpool_trainer_smoke_and_resume(tmp_path):
    pytest.importorskip("torch")
    pytest.importorskip("onnx")
    from pathlib import Path

    rng = np.random.default_rng(1)
    nant = 18
    p, q = np.triu_indices(nant, 1)
    for role in ("train", "validation"):
        d = tmp_path / "shards" / role
        d.mkdir(parents=True)
        for kind in ("real", "sim"):
            nbl = len(p)
            np.savez(
                d / f"{kind}-0-c0.npz",
                x=rng.normal(0, 1, (nbl, 4, 32, 17)).astype(np.float16),
                y=(rng.random((nbl, 4, 32)) < 0.1).astype(np.int8),
                e=rng.random((nbl, 4, 32)) > 0.05,
                a1=p.astype(np.int64),
                a2=q.astype(np.int64),
                nant=nant,
                kind=kind,
                meta="{}",
            )
    script = str(
        Path(__file__).resolve().parents[1] / "examples" / "f8_setpool_train.py"
    )
    opts = ["--seed", "2", "--steps", "24", "--device", "cpu"]
    sh = str(tmp_path / "shards")
    _run([script, sh, str(tmp_path / "a"), *opts])
    _run([script, sh, str(tmp_path / "b"), *opts, "--stop-at", "12"])
    _run([script, sh, str(tmp_path / "b"), *opts])
    import json

    ra = json.loads((tmp_path / "a" / "train.json").read_text())
    rb = json.loads((tmp_path / "b" / "train.json").read_text())
    assert ra["onnx_sha256"] == rb["onnx_sha256"]
    assert ra["weights"] == f8net.weight_count()


@pytest.mark.parametrize("level", [20, 70])
def test_which_per_baseline_planes_move_when_an_antenna_goes(level):
    """Arm A's phi inputs under one-antenna dropout (note, amendment F8-1): F3's
    planes 0-7 do not move at level 20 and move only through the per-observation
    scale at level 70; F4's spectral planes 14-21 move at both levels (their
    normalisation pools over baselines); the mask never moves."""
    from rang import f3flag as f3

    scan = _scan(nant=12)
    fl = _flagged(scan)
    sub, rows = f5.subarray(scan, np.arange(11))
    ix, ix2 = f3.index(scan), f3.index(sub)
    pos = {(int(a), int(b)): i for i, (a, b) in enumerate(ix2["ubl"])}
    sel = [
        b
        for b in range(len(ix["ubl"]))
        if (int(ix["ant1"][b]), int(ix["ant2"][b])) in pos
    ]
    sel2 = [pos[(int(ix["ant1"][b]), int(ix["ant2"][b]))] for b in sel]
    x = f5.rust_features(scan, fl, np.array(sel, np.uint32), level, 1)
    y = f5.rust_features(sub, fl[rows], np.array(sel2, np.uint32), level, 1)
    move = np.abs(x - y).max(axis=(0, 1, 2))
    f3_planes, spectral = move[:8], move[14:22]
    if level == 20:
        assert f3_planes.max() == 0.0
    else:
        assert 0.0 < f3_planes.max() < 0.25
    assert spectral.min() > 0.0
    assert move[32] == 0.0


def test_a0_inputs_are_exactly_invariant_and_its_path_runs(tmp_path):
    """Amendment F8-2: arm A0's phi inputs (planes 0-7 and the mask, level 20) are
    bit-identical on the remaining baselines when an antenna goes, and A0's path
    keeps G-perm."""
    pytest.importorskip("torch")
    pytest.importorskip("onnx")
    from rang import f3flag as f3

    pl = list(f8net.PLANE_SETS["A0"])
    scan = _scan(nant=9)
    fl = _flagged(scan)
    sub, rows = f5.subarray(scan, np.arange(8))
    ix, ix2 = f3.index(scan), f3.index(sub)
    pos = {(int(a), int(b)): i for i, (a, b) in enumerate(ix2["ubl"])}
    sel = [
        b
        for b in range(len(ix["ubl"]))
        if (int(ix["ant1"][b]), int(ix["ant2"][b])) in pos
    ]
    sel2 = [pos[(int(ix["ant1"][b]), int(ix["ant2"][b]))] for b in sel]
    x = f5.rust_features(scan, fl, np.array(sel, np.uint32), 20, 1)[..., pl]
    y = f5.rust_features(sub, fl[rows], np.array(sel2, np.uint32), 20, 1)[..., pl]
    assert np.array_equal(x, y)
    enc = f8net.build_encoder(nin=len(pl), seed=3)
    head = f5net.build(f8net.HEAD_INPUTS, True, seed=4)
    f8net.export_encoder(enc, tmp_path / "e.onnx", {"note": "test"})
    f5net.export_onnx_nchw(head, tmp_path / "h.onnx", {"note": "test"})
    e, h = f8net.graph(tmp_path / "e.onnx"), f8net.graph(tmp_path / "h.onnx")
    z0 = f8net.setpool_logits(scan, fl, e, h, level=20, degree=1, planes=pl)
    s2, _ = f5.relabel(scan, 20265201)
    z = f8net.setpool_logits(s2, fl, e, h, level=20, degree=1, planes=pl)
    assert np.max(np.abs(z - z0)) <= 1e-4


def test_central_times_is_central_dumps():
    """The rows `load_sarao(max_dumps=)` reads are `f6_shards.central_dumps`'s."""
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "examples/f6_shards.py"
    spec = importlib.util.spec_from_file_location("f6_shards_t", path)
    sh = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sh)
    for nt in (5, 31, 32, 33, 64, 101):
        times = np.repeat(np.arange(nt) * 8.0, 3)
        scan = {"times": times, "data": times[:, None], "input_flags": times[:, None]}
        scan |= {"antenna1": times, "antenna2": times}
        cut, rows = sh.central_dumps(scan)
        mid = f5.central_times(times, sh.MAX_DUMPS)
        assert (rows is None) == (mid is None)
        if mid is not None:
            assert np.array_equal(rows, np.flatnonzero(np.isin(times, mid)))
            assert len(np.unique(cut["times"])) == sh.MAX_DUMPS
