# SPDX-License-Identifier: MIT
"""F5's network for training (research/f5-flagger.md, sections 2e and 9): PyTorch,
float32, with no snelkat imports so that it runs in a NumPy-and-PyTorch-only
environment (the CUDA training venv in WSL). Inference is Rust
(`snel._core.f5flag_logits`; `f3flag_logits` and `f4flag_logits` for the
stack without a stem).

Two forms of one module:

- `stem=False`: F3's and F4's stack (`snel.f3net`, frozen JAX): five 3×3
  convolutions from `nplanes` inputs, dilations 1, 2, 4, 8, 16, 8 hidden
  channels, ReLU, "same" zero padding, 1×1 head. The flat weight order is
  `snel.f3net.flat_weights`'s, so F3/F4 weights load unchanged.
- `stem=True` (N5): a 1×1 linear stem `nplanes` → 8 without activation, then
  five 3×3 convolutions 8 → 8 with the same dilations, ReLU, head.

Flat weight order (the Rust kernels'): per layer W (ky, kx, cin, cout)
row-major then b; the stem W (cin, cout) then b; the head W (8, 1) then b.

Copyright (C) 2026 Gijs Molenaar. Licensed under the MIT License;
see `LICENSES/MIT.txt`.
"""

import math

import numpy as np

HIDDEN = 8
DILATIONS = (1, 2, 4, 8, 16)
N5_PLANES = 33


def weight_count(nplanes, stem, hidden=HIDDEN):
    n = 0
    cin = nplanes
    if stem:
        n += nplanes * hidden + hidden
        cin = hidden
    for _ in DILATIONS:
        n += 9 * cin * hidden + hidden
        cin = hidden
    return n + hidden + 1


def init_arrays(seed, nplanes, stem, hidden=HIDDEN):
    """He-normal weights, zero biases, as NumPy arrays in the flat order's
    shapes: [stem (cin, h), b]?, [(W (3, 3, cin, h), b)] * 5, (head (h, 1), b),
    h = `hidden` (8 for F3-F7; F8's capacity arm C, research/f8-flagger.md).
    Drawn from `numpy.random.default_rng(seed)` in that order (F3's order when
    `stem` is False, so `init_arrays(0, 15, False)` is F3's U3)."""
    rng = np.random.default_rng(seed)
    out = []
    cin = nplanes
    if stem:
        w = rng.normal(0, math.sqrt(1.0 / cin), (cin, hidden))
        out.append((w.astype(np.float32), np.zeros(hidden, np.float32)))
        cin = hidden
    for _ in DILATIONS:
        w = rng.normal(0, math.sqrt(2.0 / (9 * cin)), (3, 3, cin, hidden))
        out.append((w.astype(np.float32), np.zeros(hidden, np.float32)))
        cin = hidden
    head = rng.normal(0, math.sqrt(2.0 / cin), (cin, 1)).astype(np.float32)
    out.append((head, np.zeros(1, np.float32)))
    return out


def flat_from_arrays(arrays):
    return np.concatenate(
        [np.concatenate([np.ravel(w), np.ravel(b)]) for w, b in arrays]
    ).astype(np.float32)


def arrays_from_flat(flat, nplanes, stem, hidden=HIDDEN):
    flat = np.asarray(flat, np.float32)
    if flat.size != weight_count(nplanes, stem, hidden):
        raise ValueError(
            f"{flat.size} weights, expected {weight_count(nplanes, stem, hidden)}"
        )
    out, at, cin = [], 0, nplanes

    def take(shape):
        nonlocal at
        n = int(np.prod(shape))
        a = flat[at : at + n].reshape(shape)
        at += n
        return a

    if stem:
        out.append((take((cin, hidden)), take((hidden,))))
        cin = hidden
    for _ in DILATIONS:
        out.append((take((3, 3, cin, hidden)), take((hidden,))))
        cin = hidden
    out.append((take((cin, 1)), take((1,))))
    return out


def build(nplanes, stem, arrays=None, seed=0, hidden=HIDDEN):
    """The torch module, with weights from `arrays` (flat order shapes) or
    `init_arrays(seed, ...)`; `hidden` channels (8 unless F8's arm C)."""
    import torch
    from torch import nn

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.nplanes, self.has_stem, self.hidden = nplanes, stem, hidden
            self.stem = nn.Conv2d(nplanes, hidden, 1) if stem else None
            cin = hidden if stem else nplanes
            self.convs = nn.ModuleList()
            for d in DILATIONS:
                self.convs.append(nn.Conv2d(cin, hidden, 3, padding=d, dilation=d))
                cin = hidden
            self.head = nn.Conv2d(hidden, 1, 1)

        def forward(self, x):
            """Logits (N, nt, nc) of inputs (N, nt, nc, nplanes)."""
            h = x.permute(0, 3, 1, 2)
            if self.stem is not None:
                h = self.stem(h)
            for c in self.convs:
                h = torch.relu(c(h))
            return self.head(h)[:, 0]

    net = Net()
    load_arrays(
        net,
        arrays if arrays is not None else init_arrays(seed, nplanes, stem, hidden),
    )
    return net


def load_arrays(net, arrays):
    """Copy flat-order arrays into the module (HWIO → OIHW)."""
    import torch

    k = 0
    with torch.no_grad():
        if net.stem is not None:
            w, b = arrays[k]
            net.stem.weight.copy_(
                torch.from_numpy(np.ascontiguousarray(w.T[:, :, None, None]))
            )
            net.stem.bias.copy_(torch.from_numpy(b))
            k += 1
        for conv in net.convs:
            w, b = arrays[k]
            conv.weight.copy_(
                torch.from_numpy(np.ascontiguousarray(w.transpose(3, 2, 0, 1)))
            )
            conv.bias.copy_(torch.from_numpy(b))
            k += 1
        w, b = arrays[k]
        net.head.weight.copy_(
            torch.from_numpy(np.ascontiguousarray(w.T[:, :, None, None]))
        )
        net.head.bias.copy_(torch.from_numpy(b))


def to_arrays(net):
    """The module's weights in flat-order shapes (OIHW → HWIO)."""
    out = []
    if net.stem is not None:
        w = net.stem.weight.detach().cpu().numpy()[:, :, 0, 0].T
        out.append((np.ascontiguousarray(w), net.stem.bias.detach().cpu().numpy()))
    for conv in net.convs:
        w = conv.weight.detach().cpu().numpy().transpose(2, 3, 1, 0)
        out.append((np.ascontiguousarray(w), conv.bias.detach().cpu().numpy()))
    w = net.head.weight.detach().cpu().numpy()[:, :, 0, 0].T
    out.append((np.ascontiguousarray(w), net.head.bias.detach().cpu().numpy()))
    return [(a.astype(np.float32), b.astype(np.float32)) for a, b in out]


def bce(z, label):
    """Unweighted binary cross-entropy over cells with label 0 or 1 (−1
    ignored), F3's form."""
    import torch

    keep = label >= 0
    y = torch.where(keep, label, torch.zeros_like(label)).to(z.dtype)
    ce = torch.clamp(z, min=0) - z * y + torch.log1p(torch.exp(-torch.abs(z)))
    n = torch.clamp(keep.sum(), min=1)
    return torch.where(keep, ce, torch.zeros_like(ce)).sum() / n


def export_onnx(net, path, header, nt=16, nc=256):
    """ONNX (opset 17) of the module, inputs (N, nt, nc, nplanes) with dynamic
    N, nt and nc; `header` (a JSON-serialisable dict) goes in
    `metadata_props` under "snel.learned"."""
    import json

    import onnx
    import torch

    x = torch.zeros(1, nt, nc, net.nplanes)
    torch.onnx.export(
        net,
        x,
        str(path),
        opset_version=17,
        input_names=["planes"],
        output_names=["logits"],
        dynamic_axes={
            "planes": {0: "n", 1: "nt", 2: "nc"},
            "logits": {0: "n", 1: "nt", 2: "nc"},
        },
        dynamo=False,
    )
    model = onnx.load(str(path))
    p = model.metadata_props.add()
    p.key = "snel.learned"
    p.value = json.dumps(header, sort_keys=True)
    onnx.save(model, str(path))


SARAO_ACKNOWLEDGEMENT = (
    "The MeerKAT telescope is operated by the South African Radio Astronomy Observatory, "
    "which is a facility of the National Research Foundation, an agency of the Department "
    "of Science, Technology and Innovation."
)
WEIGHTS_LICENCE = "CC-BY-4.0"  # owner, 2026-11-20 (research/f6-flagger.md, section 3)


def strip_identity(model):
    """Remove Identity nodes (newer PyTorch's TorchScript exporter emits them
    for initialisers; the contract's interpreter runs Conv and Relu only), by
    wiring each consumer, and the graph outputs, to the Identity's input."""
    g = model.graph
    alias = {}
    keep = []
    for n in g.node:
        if n.op_type == "Identity":
            alias[n.output[0]] = n.input[0]
        else:
            keep.append(n)
    if not alias:
        return model

    def root(name):
        while name in alias:
            name = alias[name]
        return name

    for n in keep:
        for i, name in enumerate(n.input):
            n.input[i] = root(name)
    out_names = {o.name for o in g.output}
    for name in out_names & set(alias):
        # an output produced by an Identity: rename its producer's output instead
        src = root(name)
        for n in keep:
            for i, o in enumerate(n.output):
                if o == src:
                    n.output[i] = name
            for i, x in enumerate(n.input):
                if x == src:
                    n.input[i] = name
    del g.node[:]
    g.node.extend(keep)
    return model


def export_onnx_nchw(net, path, header, opset=17):
    """The contract's form (research/dl1-contract.md; F6, research/f6-flagger.md):
    input `planes` (N, C, T, F), output `logits` (N, 1, T, F), Conv and Relu
    nodes only (no permute, no slicing), dynamic N, T, F; `header` (a full
    `snel.learned` header) in metadata_props under "snel.learned". The
    stem, if any, is the first (1×1, linear) Conv."""
    import json

    import onnx
    import torch
    from torch import nn

    class NCHW(nn.Module):
        def __init__(self, inner):
            super().__init__()
            self.inner = inner

        def forward(self, x):
            h = x
            if self.inner.stem is not None:
                h = self.inner.stem(h)
            for c in self.inner.convs:
                h = torch.relu(c(h))
            return self.inner.head(h)

    wrapped = NCHW(net.eval()).eval()
    x = torch.zeros(1, net.nplanes, 8, 16)
    torch.onnx.export(
        wrapped,
        (x,),
        str(path),
        input_names=["planes"],
        output_names=["logits"],
        dynamic_axes={
            "planes": {0: "N", 2: "T", 3: "F"},
            "logits": {0: "N", 2: "T", 3: "F"},
        },
        opset_version=opset,
        dynamo=False,
        do_constant_folding=False,
    )
    model = strip_identity(onnx.load(str(path)))
    del model.metadata_props[:]
    entry = model.metadata_props.add()
    entry.key = "snel.learned"
    entry.value = json.dumps(header, sort_keys=True)
    model.producer_name = "snel.f5net"
    onnx.checker.check_model(model)
    onnx.save(model, str(path))
    return path
