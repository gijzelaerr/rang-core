"""F8 cost headroom (research/f8-flagger.md, section 6): where N5's time goes at
level 70, and what a wider network would cost, with untrained weights (the
weights do not change the work; F6 Amendment 2d-2's precedent).

Times on one set (default ESO137 chunk 0, F7's cost set; neither validation nor
held out): W3; the hand-written N5 kernel (`f5flag_logits`, U5 at the level);
the antenna and block pass alone (`f5flag_antenna`); the materialised planes of
every baseline (`f5flag_features`); and the contract's interpreter
(`learned_interp_run`) on those planes for untrained conv-only exports at each
hidden width. The interpreter's time per width is the network's cost in the
reference runtime; its ratio to width 8 is the factor the kernel's network
part would grow by. Indicative unless run under an exclusive hold.

Usage: python examples/f8_cost_split.py OUT.json [--set eso:0] [--level 70]
       [--degree 1] [--hidden 8,12,14] [--repeats 3] [--chunk 128]
"""

import argparse
import json
import os
import tempfile
import time
import types
from pathlib import Path

import numpy as np
from rang import f3flag as f3
from rang import f5flag as f5
from rang import f5net, learned


def timed(fn, repeats):
    walls, out = [], None
    for _ in range(repeats):
        t0 = time.perf_counter()
        out = fn()
        walls.append(time.perf_counter() - t0)
    return out, walls


def untrained_onnx(nplanes, hidden, path):
    net = f5net.build(nplanes, True, seed=0, hidden=hidden)
    header = {
        "format": 1,
        "stage": "flag",
        "architecture": "f5-n5",
        "hyperparameters": {"hidden": hidden, "nplanes": nplanes},
        "note": "untrained, cost measurement only (F8)",
    }
    f5net.export_onnx_nchw(net, path, header)
    return types.SimpleNamespace(payload=Path(path).read_bytes())


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out")
    p.add_argument("--set", default="eso:0")
    p.add_argument("--level", type=int, default=70)
    p.add_argument("--degree", type=int, default=1)
    p.add_argument("--hidden", default="8,12,14")
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--chunk", type=int, default=128)
    a = p.parse_args()
    scan = f5.load(a.set)
    rec = {
        "set": a.set,
        "level": a.level,
        "degree": a.degree,
        "threads": os.environ.get("RAYON_NUM_THREADS"),
        "rows": len(scan["times"]),
    }
    w3, rec["w3_s"] = timed(lambda: f3.w3_flags(scan), a.repeats)
    n = f5.nplanes(a.level)
    u5 = f5net.flat_from_arrays(f5net.init_arrays(0, n, True))
    _, rec["n5_kernel_s"] = timed(
        lambda: f5.rust_logits(scan, w3, u5, a.level, a.degree), a.repeats
    )
    _, rec["antenna_pass_s"] = timed(
        lambda: f5.rust_antenna(scan, w3, a.level, a.degree), a.repeats
    )
    ix = f3.index(scan)
    nbl = len(ix["ubl"])
    rec["baselines"] = int(nbl)
    chunks = [
        np.arange(s, min(s + a.chunk, nbl), dtype=np.uint32)
        for s in range(0, nbl, a.chunk)
    ]
    t0 = time.perf_counter()
    planes = [f5.rust_features(scan, w3, c, a.level, a.degree) for c in chunks]
    rec["features_all_s"] = time.perf_counter() - t0
    rec["cells"] = int(sum(x.shape[0] * x.shape[1] * x.shape[2] for x in planes))
    nchw = [np.ascontiguousarray(x.transpose(0, 3, 1, 2)) for x in planes]
    rec["interpreter_s"] = {}
    rec["weights"] = {}
    with tempfile.TemporaryDirectory() as td:
        for h in [int(v) for v in a.hidden.split(",")]:
            wf = untrained_onnx(n, h, Path(td) / f"u-h{h}.onnx")
            rec["weights"][h] = f5net.weight_count(n, True, h)
            _, walls = timed(
                lambda wf=wf: [learned.run_reference(wf, x) for x in nchw], a.repeats
            )
            rec["interpreter_s"][h] = walls
    med = lambda v: float(np.median(v))
    base = med(rec["interpreter_s"][min(rec["interpreter_s"])])
    rec["interpreter_ratio"] = {
        h: med(v) / base for h, v in rec["interpreter_s"].items()
    }
    Path(a.out).write_text(json.dumps(rec, indent=1))
    print(json.dumps(rec))


if __name__ == "__main__":
    main()
