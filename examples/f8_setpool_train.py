"""F8 arm A: train the set-pooling network (research/f8-flagger.md, section 3).

Shards from `f6_shards.py --setpool` (every baseline's per-baseline planes on
channel crops). One step: a shard (real : simulation = 1 : 1, real batches
balanced SARAO : F4-era as F7's P1), a uniform random sub-array of 16 to N
live antennas of it (arm S's draw, so A always trains on sub-arrays), phi on
every baseline of the sub-array, the pooling, the head on BATCH baselines drawn
from it, unweighted BCE over their non-ignored cells. Adam 1e-3, 30,000 steps,
generator `default_rng(1000 + seed)`. Checkpoints every 1,000 steps and every
10 minutes (f5_train's format and sha256), resumable; GPU_CHECK as f5_train.

Usage: python examples/f8_setpool_train.py SHARDS OUT --seed 2 [--steps 30000]
       [--stop-at N] [--device cpu|cuda]
Writes OUT/encoder.onnx, OUT/head.onnx, OUT/weights.pt, OUT/train.json.
"""

import argparse
import hashlib
import importlib.util
import json
import time
from pathlib import Path

import numpy as np
import torch
from rang import f5net, f8net

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("f5_train", HERE / "f5_train.py")
ft = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ft)

BATCH = 32
LO = 16
RATE = 1e-3


def load(role_dir):
    out = {"real": [], "sim": []}
    for p in sorted(Path(role_dir).glob("*-c[0-9].npz")):
        z = np.load(p)
        out[str(z["kind"])].append(
            {
                "name": p.name,
                "x": ft.npz_memmap(p, "x"),
                "y": ft.npz_memmap(p, "y"),
                "e": ft.npz_memmap(p, "e"),
                "a1": z["a1"],
                "a2": z["a2"],
                "nant": int(z["nant"]),
                "planes": [int(v) for v in z["planes"]]
                if "planes" in z
                else list(f8net.PER_BASELINE),
            }
        )
    return out


def draw(rng, sh, device, sub=True):
    """Tensors of one step: planes (nbl, 17, T, W), labels, eligibility, antennas
    of the baselines inside a random sub-array, and BATCH head baselines."""
    a1, a2 = sh["a1"], sh["a2"]
    live = np.unique(np.concatenate([a1, a2]))
    if sub and len(live) > LO:
        n = int(rng.integers(LO, len(live) + 1))
        keep = np.sort(rng.choice(live, n, replace=False))
    else:
        keep = live
    bl = np.flatnonzero(np.isin(a1, keep) & np.isin(a2, keep))
    sel = np.sort(rng.choice(len(bl), min(BATCH, len(bl)), replace=False))
    x = np.asarray(sh["x"][bl], np.float32).transpose(0, 3, 1, 2)
    t = lambda v: torch.from_numpy(np.ascontiguousarray(v)).to(device)
    return (
        t(x),
        t(np.asarray(sh["y"][bl][sel], np.int8)),
        t(np.asarray(sh["e"][bl], np.float32)),
        t(a1[bl].astype(np.int64)),
        t(a2[bl].astype(np.int64)),
        sh["nant"],
        t(sel.astype(np.int64)),
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("shards", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--steps", type=int, default=30000)
    ap.add_argument("--stop-at", type=int)
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    a = ap.parse_args()
    torch.use_deterministic_algorithms(True)
    a.out.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    train, val = load(a.shards / "train"), load(a.shards / "validation")
    t_load = time.perf_counter() - t0
    first = (train["real"] or train["sim"])[0]
    planes = first["planes"]
    enc = f8net.build_encoder(nin=len(planes), seed=a.seed).to(a.device)
    head = f5net.build(f8net.HEAD_INPUTS, True, seed=a.seed + 100).to(a.device)
    params = list(enc.parameters()) + list(head.parameters())
    opt = torch.optim.Adam(params, lr=RATE, betas=(0.9, 0.999), eps=1e-8)
    rng = np.random.default_rng(1000 + a.seed)
    ck = a.out / "ckpt.pt"
    step, curve, run, resumed = 0, [], 0.0, []
    if ck.exists():
        st = ft.load_ckpt(ck)
        enc.load_state_dict(st["enc"])
        head.load_state_dict(st["head"])
        opt.load_state_dict(st["opt"])
        rng.bit_generator.state = st["rng"]
        step, curve, run, resumed = st["step"], st["curve"], st["run"], st["resumed"]
        resumed = [*resumed, step]

    def save():
        ft.save_ckpt(
            ck,
            {
                "enc": enc.state_dict(),
                "head": head.state_dict(),
                "opt": opt.state_dict(),
                "rng": rng.bit_generator.state,
                "step": step,
                "curve": curve,
                "run": run,
                "resumed": resumed,
            },
        )

    t1 = last = time.perf_counter()
    while step < a.steps:
        step += 1
        kind = "real" if rng.random() < 0.5 else "sim"
        pool = train[kind] or train["sim" if kind == "real" else "real"]
        if kind == "real":
            sarao = [s for s in pool if s["name"].startswith("sarao-")]
            other = [s for s in pool if not s["name"].startswith("sarao-")]
            if sarao and other:
                pool = sarao if rng.random() < 0.5 else other
        x, y, e, a1, a2, nant, sel = draw(
            rng, pool[rng.integers(0, len(pool))], a.device
        )
        z = f8net.setpool_forward(enc, head, x, a1, a2, e, nant, sel)
        loss = f5net.bce(z, y)
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        if step % 50 == 0:
            run += float(loss.detach())
        if step % 1000 == 0:
            curve.append(
                {"step": step, "loss": run / 20, "seconds": time.perf_counter() - t1}
            )
            run = 0.0
            print(json.dumps(curve[-1]), flush=True)
        if step % 1000 == 0 or time.perf_counter() - last >= 600 or step == a.steps:
            save()
            last = time.perf_counter()
            if a.stop_at is not None and step >= a.stop_at:
                print(json.dumps({"stopped_at": step}), flush=True)
                return
            if step < a.steps and ft.gpu_yield():
                raise SystemExit(3)
    # validation loss: full arrays, every baseline's head
    tot, n = 0.0, 0
    vrng = np.random.default_rng(7)
    enc.eval()
    head.eval()
    with torch.no_grad():
        for sh in val["real"] + val["sim"]:
            x, y, e, a1, a2, nant, _ = draw(vrng, sh, a.device, sub=False)
            zz = f8net.setpool_forward(enc, head, x, a1, a2, e, nant).double().cpu()
            yy = torch.from_numpy(np.asarray(sh["y"][: len(a1)], np.int8)).long()
            keep = yy >= 0
            ce = (
                torch.clamp(zz, min=0)
                - zz * (yy == 1)
                + torch.log1p(torch.exp(-zz.abs()))
            )
            tot += float(ce[keep].sum())
            n += int(keep.sum())
    vl = tot / max(n, 1)
    hdr = {
        "stage": "flag",
        "architecture": "f8-setpool",
        "seed": a.seed,
        "steps": a.steps,
        "validation_loss": vl,
        "per_baseline_planes": planes,
    }
    f8net.export_encoder(enc.cpu(), a.out / "encoder.onnx", {**hdr, "graph": "phi"})
    f5net.export_onnx_nchw(head.cpu(), a.out / "head.onnx", {**hdr, "graph": "rho"})
    torch.save(
        {"enc": enc.state_dict(), "head": head.state_dict()}, a.out / "weights.pt"
    )
    sha = {
        g: hashlib.sha256((a.out / f"{g}.onnx").read_bytes()).hexdigest()
        for g in ("encoder", "head")
    }
    rec = {
        **hdr,
        "weights": f8net.weight_count(nin=len(planes)),
        "curve": curve,
        "resumed_at": resumed,
        "load_seconds": t_load,
        "train_seconds_this_run": time.perf_counter() - t1,
        "device": a.device,
        "torch": torch.__version__,
        "onnx_sha256": sha,
        "train_shards": {k: [s["name"] for s in v] for k, v in train.items()},
        "validation_shards": {k: [s["name"] for s in v] for k, v in val.items()},
    }
    (a.out / "train.json").write_text(json.dumps(rec, indent=1))
    print(json.dumps({"validation_loss": vl, **sha}))


if __name__ == "__main__":
    main()
