# tfcrop-8 probe helpers (research/v8d-tfcrop.md; labelled probe)
import json, subprocess, sys, shutil
from pathlib import Path
import numpy as np

W = "C:/Users/gijsm/Worktrees/rang/tfcrop-8"
sys.path.insert(0, W + "/tools/oracles/casa")
sys.path.insert(0, W + "/python")
import tfcrop_template as tt, tfcrop_readout as ro

ROOT = Path("D:/rang/outputs/tfcrop-8-20261205/probes")
PY = sys.executable


def batch(name, arms, groups, seed, e=0.02, k_tests=8, cutoff=3.0):
    """groups: list of dict(name, A, m0, range). arms: {arm: extra call params}.
    Writes ROOT/name/{RO.npz, RO.json, spec.json, job.json}."""
    P = ROOT / name
    P.mkdir(parents=True, exist_ok=True)
    for f in ("t24x40x256.ms.json",):
        shutil.copy(ROOT / f, P / f)
    if not (P / "t24x40x256.ms").exists():
        shutil.copytree(ROOT / "t24x40x256.ms", P / "t24x40x256.ms")
    gs = [
        {
            "name": g["name"],
            "A": list(map(float, g["A"])),
            "m0": list(map(float, g.get("m0", np.zeros(len(g["A"]))))),
            "e": e,
            "range": g["range"],
        }
        for g in groups
    ]
    spec = {
        "seed": seed,
        "planes_per_group": 1104 // len(gs),
        "k_tests": k_tests,
        "cutoff": cutoff,
        "groups": gs,
    }
    (P / "spec.json").write_text(json.dumps(spec))
    subprocess.run(
        [
            PY,
            W + "/tools/oracles/casa/tfcrop_readout.py",
            "design",
            str(P / "spec.json"),
            str(P / "t24x40x256.ms.json"),
            str(P),
            "RO",
        ],
        check=True,
    )
    job = [
        {
            "name": f"RO.{arm}",
            "template": "/p/t24x40x256.ms",
            "data": "/p/RO.npz",
            "calls": [
                {"mode": "tfcrop", "flagdimension": "freq", "extendflags": False} | call
            ],
        }
        for arm, call in arms.items()
    ]
    (P / "job.json").write_text(json.dumps(job, indent=1))
    return P


def groups(name, arm):
    spec = json.loads((ROOT / name / "spec.json").read_text())
    g = ro.group_planes(str(ROOT / name), "RO", arm)
    return [(spec["groups"][gi]["name"], a, fl) for gi, (a, fl) in sorted(g.items())]


from rang import tfcrop as _tf


def wrong(a, fl, F, cut=3.0):
    u = (a / F[None, None] - 1).reshape(-1, a.shape[2])
    got = _tf.row_flags(u, np.ones(u.shape, bool), cut).reshape(a.shape)
    return int((got != fl).sum())
