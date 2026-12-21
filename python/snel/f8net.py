# SPDX-License-Identifier: MIT
"""F8's arms A and C (research/f8-flagger.md, section 3).

Arm A, set pooling: the hand-made pooled planes (F3's antenna and array medians,
planes 8-13; 2c's six and 2d's four, planes 22-31) are dropped. A per-baseline
encoder phi (1x1 linear stem, two dilated 3x3 layers, ReLU; 8 channels) runs on
each baseline's own planes (`PER_BASELINE`: planes 0-7, 14-21 and the mask of a
33-input level). A fixed, permutation-invariant pooling then gives, per cell
(t, f) and baseline b = (p, q):

- m_p, m_q: the masked mean of phi over the other eligible baselines of antenna
  p (of q), leaving b itself out;
- M: the masked mean of phi over every eligible baseline;
- c: 1/sqrt(n_p - 1) + 1/sqrt(n_q - 1), the counts behind m_p and m_q;

and the head rho (N5's form, `snel.f5net` with 33 inputs) reads
[phi_b, m_p + m_q, |m_p - m_q|, M, c] (4 E + 1 = 33 channels). phi and rho are
each a conv-only graph; the pooling is not a graph node (the swap contract has
one graph per file, so shipping A needs a contract amendment, section 9).

Arm C, capacity: N5 at `hidden` channels, run through the contract's reference
interpreter on the kernel's materialised planes (the hand-written kernel has 8
channels fixed).

Inference here uses snelkat's Rust planes (`snel.f5flag.rust_features`), the
reference interpreter (`snel.learned.run_reference`) and NumPy for the pooling
(float64 sums, so a relabelling of the antennas changes no output beyond
float32 rounding of the same sums). Training uses the PyTorch twins below.

Copyright (C) 2026 Gijs Molenaar. Licensed under the MIT License;
see `LICENSES/MIT.txt`.
"""

import types

import numpy as np

from . import f5net

EMBED = 8
ENC_DILATIONS = (1, 2)
PER_BASELINE = tuple(range(8)) + tuple(range(14, 22)) + (32,)
NIN = len(PER_BASELINE)
# Amendment F8-2 (research/f8-flagger.md): arm A0 reads only F3's planes 0-7 and the
# mask at level 20, which do not move when an antenna goes (amendment F8-1's test).
PLANE_SETS = {"A": PER_BASELINE, "A0": (*range(8), 32)}
HEAD_INPUTS = 4 * EMBED + 1


def encoder_weight_count(nin=NIN, embed=EMBED):
    return nin * embed + embed + len(ENC_DILATIONS) * (9 * embed * embed + embed)


def weight_count(nin=NIN, embed=EMBED):
    return encoder_weight_count(nin, embed) + f5net.weight_count(HEAD_INPUTS, True)


# -- the pooling (NumPy, the reference) -----------------------------------------------


def pool_sums(phi, ant1, ant2, elig, nant):
    """Per-antenna and array sums of phi over eligible cells, float64."""
    w = np.asarray(elig, np.float64)
    pw = np.asarray(phi, np.float64) * w[:, None]
    s = np.zeros((nant,) + pw.shape[1:])
    n = np.zeros((nant,) + w.shape[1:])
    np.add.at(s, ant1, pw)
    np.add.at(s, ant2, pw)
    np.add.at(n, ant1, w)
    np.add.at(n, ant2, w)
    return {"s": s, "n": n, "tot": pw.sum(0), "ntot": w.sum(0)}


def pool_rows(phi, sums, ant1, ant2, elig, sl=slice(None)):
    """Head inputs (len(sl), 4E + 1, T, F) float32 of the baselines `sl`."""
    s, n, tot, ntot = sums["s"], sums["n"], sums["tot"], sums["ntot"]
    ph = np.asarray(phi[sl], np.float64)
    w = np.asarray(elig[sl], np.float64)
    pw = ph * w[:, None]
    a, b = ant1[sl], ant2[sl]
    cp = n[a] - w
    cq = n[b] - w
    mp = (s[a] - pw) / np.maximum(cp, 1.0)[:, None]
    mq = (s[b] - pw) / np.maximum(cq, 1.0)[:, None]
    big_m = np.broadcast_to((tot / np.maximum(ntot, 1.0)[None])[None], ph.shape)
    c = 1.0 / np.sqrt(np.maximum(cp, 1.0)) + 1.0 / np.sqrt(np.maximum(cq, 1.0))
    h = np.concatenate([ph, mp + mq, np.abs(mp - mq), big_m, c[:, None]], axis=1)
    return np.ascontiguousarray(h, np.float32)


def pool_numpy(phi, ant1, ant2, elig, nant):
    """Head inputs (nbl, 4E + 1, T, F) float32 from phi (nbl, E, T, F), the
    baselines' antennas and their eligible cells elig (nbl, T, F)."""
    ant1, ant2 = np.asarray(ant1, np.int64), np.asarray(ant2, np.int64)
    return pool_rows(phi, pool_sums(phi, ant1, ant2, elig, nant), ant1, ant2, elig)


# -- PyTorch twins (training) ----------------------------------------------------------


def build_encoder(nin=NIN, embed=EMBED, seed=0):
    """phi: (N, nin, T, F) -> (N, E, T, F); He-normal weights from
    `numpy.random.default_rng(seed)`, zero biases."""
    import torch
    from torch import nn

    class Encoder(nn.Module):
        def __init__(self):
            super().__init__()
            self.nin, self.embed = nin, embed
            self.stem = nn.Conv2d(nin, embed, 1)
            self.convs = nn.ModuleList(
                nn.Conv2d(embed, embed, 3, padding=d, dilation=d) for d in ENC_DILATIONS
            )

        def forward(self, x):
            h = self.stem(x)
            for c in self.convs:
                h = torch.relu(c(h))
            return h

    net = Encoder()
    rng = np.random.default_rng(seed)
    with torch.no_grad():
        net.stem.weight.copy_(
            torch.from_numpy(
                rng.normal(0, np.sqrt(1.0 / nin), (embed, nin, 1, 1)).astype(np.float32)
            )
        )
        net.stem.bias.zero_()
        for c in net.convs:
            c.weight.copy_(
                torch.from_numpy(
                    rng.normal(
                        0, np.sqrt(2.0 / (9 * embed)), (embed, embed, 3, 3)
                    ).astype(np.float32)
                )
            )
            c.bias.zero_()
    return net


def pool_torch(phi, ant1, ant2, elig, nant):
    """`pool_numpy` in PyTorch (float32, differentiable); phi (nbl, E, T, F),
    ant1/ant2 long (nbl,), elig float (nbl, T, F)."""
    import torch

    _, e, nt, nf = phi.shape
    w = elig.to(phi.dtype)
    pw = phi * w[:, None]
    s = torch.zeros((nant, e, nt, nf), dtype=phi.dtype, device=phi.device)
    n = torch.zeros((nant, nt, nf), dtype=phi.dtype, device=phi.device)
    s = s.index_add(0, ant1, pw).index_add(0, ant2, pw)
    n = n.index_add(0, ant1, w).index_add(0, ant2, w)
    tot = pw.sum(0)
    ntot = w.sum(0)
    cp = n[ant1] - w
    cq = n[ant2] - w
    mp = (s[ant1] - pw) / torch.clamp(cp, min=1.0)[:, None]
    mq = (s[ant2] - pw) / torch.clamp(cq, min=1.0)[:, None]
    big_m = (tot / torch.clamp(ntot, min=1.0)[None]).expand_as(phi)
    c = torch.rsqrt(torch.clamp(cp, min=1.0)) + torch.rsqrt(torch.clamp(cq, min=1.0))
    return torch.cat([phi, mp + mq, torch.abs(mp - mq), big_m, c[:, None]], 1)


def head_nchw(head, h):
    """N5's forward on NCHW input (`f5net.build` takes NHWC)."""
    import torch

    if head.stem is not None:
        h = head.stem(h)
    for c in head.convs:
        h = torch.relu(c(h))
    return head.head(h)[:, 0]


def setpool_forward(encoder, head, x, ant1, ant2, elig, nant, sel=None):
    """Logits (len(sel) or nbl, T, F) of every baseline's per-baseline planes x
    (nbl, nin, T, F); the head runs only on the baselines `sel` (all if None)."""
    phi = encoder(x)
    h = pool_torch(phi, ant1, ant2, elig, nant)
    if sel is not None:
        h = h[sel]
    return head_nchw(head, h)


# -- export ----------------------------------------------------------------------------


def export_encoder(encoder, path, header, opset=17):
    """phi as a conv-only ONNX graph, NCHW, dynamic N, T, F, header under
    `snel.learned` (as `f5net.export_onnx_nchw`)."""
    import json

    import onnx
    import torch

    x = torch.zeros(1, encoder.nin, 8, 16)
    torch.onnx.export(
        encoder.eval(),
        (x,),
        str(path),
        input_names=["planes"],
        output_names=["embedding"],
        dynamic_axes={
            "planes": {0: "N", 2: "T", 3: "F"},
            "embedding": {0: "N", 2: "T", 3: "F"},
        },
        opset_version=opset,
        dynamo=False,
        do_constant_folding=False,
    )
    model = f5net.strip_identity(onnx.load(str(path)))
    del model.metadata_props[:]
    entry = model.metadata_props.add()
    entry.key = "snel.learned"
    entry.value = json.dumps(header, sort_keys=True)
    model.producer_name = "snel.f8net"
    onnx.checker.check_model(model)
    onnx.save(model, str(path))
    return path


def graph(path_or_bytes):
    """A graph for `snel.learned.run_reference` (it reads `.payload`)."""
    if isinstance(path_or_bytes, (bytes, bytearray)):
        return types.SimpleNamespace(payload=bytes(path_or_bytes))
    with open(path_or_bytes, "rb") as f:
        return types.SimpleNamespace(payload=f.read())


# -- inference (scoring on validation and held-out sets) -------------------------------


def _cells(scan, flagged):
    from . import f3flag as f3

    ix = f3.index(scan)
    nbl, nt = len(ix["ubl"]), ix["nt"]
    nc = np.asarray(flagged).shape[1]
    elig = np.zeros((nbl, nt, nc), bool)
    elig[ix["bl"], ix["t"]] = ~np.asarray(flagged, bool)
    return ix, elig


def _planes(scan, flagged, chunk, level, degree, data):
    from . import f5flag as f5

    ix = _cells(scan, flagged)[0]
    nbl = len(ix["ubl"])
    for s in range(0, nbl, chunk):
        sel = np.arange(s, min(s + chunk, nbl), dtype=np.uint32)
        yield sel, f5.rust_features(scan, flagged, sel, level, degree, data)


def _to_rows(ix, per_bl):
    return np.ascontiguousarray(per_bl[ix["bl"], ix["t"]], np.float32)


def interp_logits(scan, flagged, net, level=70, degree=1, data=None, chunk=128):
    """Arm C: N5 at any width through the reference interpreter, (rows, chans)
    like `snel.f5flag.rust_logits`."""
    from . import learned

    ix, elig = _cells(scan, flagged)
    out = np.zeros(elig.shape, np.float32)
    for sel, x in _planes(scan, flagged, chunk, level, degree, data):
        y = learned.run_reference(net, np.ascontiguousarray(x.transpose(0, 3, 1, 2)))
        out[sel] = y[:, 0]
    return _to_rows(ix, out)


def setpool_logits(
    scan, flagged, encoder, head, level=70, degree=1, data=None, chunk=128, planes=None
):
    """Arm A's logits (rows, chans): planes in Rust, phi and rho through the
    reference interpreter, the pooling in NumPy over every baseline."""
    from . import learned

    ix, elig = _cells(scan, flagged)
    nbl, nt, nc = elig.shape
    phi = np.zeros((nbl, EMBED, nt, nc), np.float32)
    pb = list(PER_BASELINE if planes is None else planes)
    for sel, x in _planes(scan, flagged, chunk, level, degree, data):
        u = np.ascontiguousarray(x[..., pb].transpose(0, 3, 1, 2))
        phi[sel] = learned.run_reference(encoder, u)
    a1 = np.asarray(ix["ant1"], np.int64)
    a2 = np.asarray(ix["ant2"], np.int64)
    nant = int(max(int(scan["nant"]), a1.max() + 1, a2.max() + 1))
    sums = pool_sums(phi, a1, a2, elig, nant)
    out = np.zeros((nbl, nt, nc), np.float32)
    for s in range(0, nbl, chunk):
        sl = slice(s, min(s + chunk, nbl))
        # the pools need every baseline; only the head's input is chunked
        h = pool_rows(phi, sums, a1, a2, elig, sl)
        out[sl] = learned.run_reference(head, h)[:, 0]
    return _to_rows(ix, out)


def method_logits(rec, scan, flagged, data=None):
    """Logits of a method record whose `runtime` names arm C (`interp`, one
    ONNX graph) or arm A (`setpool`, encoder and head graphs)."""
    rt = rec["runtime"]
    level, degree = int(rec["level"]), int(rec["degree"])
    if rt["kind"] == "interp":
        return interp_logits(scan, flagged, graph(rt["onnx"]), level, degree, data)
    if rt["kind"] == "setpool":
        return setpool_logits(
            scan,
            flagged,
            graph(rt["encoder"]),
            graph(rt["head"]),
            level,
            degree,
            data,
            planes=rt.get("planes"),
        )
    raise ValueError(f"unknown runtime {rt['kind']!r}")
