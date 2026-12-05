# d04: d02's band shapes with mirrored Gaussian rows (no readout test cells): control for d02's design
import sys, json, shutil

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, lib8d as L
from pathlib import Path

P = L.ROOT / "d04"
P.mkdir(exist_ok=True)
shutil.copy(L.ROOT / "t24x40x256.ms.json", P)
shutil.copytree(L.ROOT / "t24x40x256.ms", P / "t24x40x256.ms", dirs_exist_ok=True)
info = json.load(open(P / "t24x40x256.ms.json"))
nbl, ntime, nchan = info["nbl"], info["ntime"], info["nchan"]
rng = np.random.default_rng(8004)
n = 256
f = np.arange(n)
eta = 0.01
shapes = [(0.3, 30, s) for s in (0, 0.003, 0.01, 0.03)] + [
    (1.0, 20, s) for s in (0, 0.003, 0.01, 0.03)
]
data = np.zeros((nbl * ntime, nchan, 4), np.complex64)
planes = []
for k in range(nbl * 4):
    gi = k * len(shapes) // (nbl * 4)
    h, W, sA = shapes[gi]
    A = (
        2
        * (1 + h * np.maximum(0, 1 - f / W) ** 2)
        * (1 + eta * (-1.0) ** f)
        * (1 + sA * rng.standard_normal(n))
    )
    v = rng.normal(0, 0.04, (ntime // 2, n))
    vv = np.concatenate([v, -v])
    b, c = divmod(k, 4)
    data[b::nbl, :, c] = (A[None] * (1 + vv)).astype(np.complex64)
    planes.append([b, c, gi])
np.savez(P / "RO.npz", data=data, flag=np.zeros(data.shape, bool))
(P / "RO.json").write_text(
    json.dumps({"planes": planes, "ngroups": len(shapes)} | info)
)
(P / "spec.json").write_text(
    json.dumps({"groups": [{"name": f"h{h}-W{W}-n{sA}"} for h, W, sA in shapes]})
)
job = [
    {
        "name": f"RO.{arm}",
        "template": "/p/t24x40x256.ms",
        "data": "/p/RO.npz",
        "calls": [
            {"mode": "tfcrop", "flagdimension": "freq", "extendflags": False} | c
        ],
    }
    for arm, c in {
        "line": {"freqfit": "line"},
        "p1": {"maxnpieces": 1},
        "p7": {},
    }.items()
]
(P / "job.json").write_text(json.dumps(job, indent=1))
