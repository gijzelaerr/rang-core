# d05: steep-end membership probes (research/v8d-tfcrop.md 8.4; labelled probe). Design committed before generation.
# Base: flat band 2 (1 + eta s_f), eta 0.01, s_f alternating, times a low-end excess (1 + h max(0, 1 - f/W)^2);
# rows mirrored Gaussian (sd 0.04, as d03/d04), no readout test cells; A shared by the planes of a group.
import sys, json, shutil

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, lib8d as L

P = L.ROOT / "d05"
P.mkdir(exist_ok=True)
shutil.copy(L.ROOT / "t24x40x256.ms.json", P)
shutil.copytree(L.ROOT / "t24x40x256.ms", P / "t24x40x256.ms", dirs_exist_ok=True)
info = json.load(open(P / "t24x40x256.ms.json"))
nbl, ntime, nchan = info["nbl"], info["ntime"], info["nchan"]
n = 256
f = np.arange(n)
eta = 0.01
alt = (-1.0) ** f


def base(h, W, scale=1.0):
    return scale * 2 * (1 + h * np.maximum(0, 1 - f / W) ** 2) * (1 + eta * alt)


G = []
# G1 dip: channels inside CASA's extra-excluded end zone set to the flat level (residual <= 0)
for h, W, ch in (
    (0.3, 30, (18, 19)),
    (0.3, 30, (10, 11)),
    (1.0, 20, (13, 14)),
    (1.0, 20, (8, 9)),
):
    A = base(h, W)
    A[list(ch)] = 2 * (1 + eta * alt[list(ch)])
    G.append((f"dip-h{h}-W{W}-c{ch[0]}", A))
# G2 adjacency: two adjacent channels raised by (1 + t eta) at 1, 2, 5, 20 channels past the line arm's boundary (22) and far field
for t in (2.5, 4.0):
    for c in (23, 24, 27, 42, 150):
        A = base(0.3, 30)
        A[[c, c + 1]] *= 1 + t * eta
        G.append((f"adj-t{t}-c{c}", A))
# G3 shape ladders (noise-free): h at W = 30, W at h = 0.3
for h in (0.05, 0.1, 0.2, 0.4, 0.5, 0.7, 1.5, 2.0):
    G.append((f"lad-h{h}-W30", base(h, 30)))
for W in (10, 15, 20, 45, 90):
    G.append((f"lad-h0.3-W{W}", base(0.3, W)))
# G4 amplitude scale
for h, W in ((0.3, 30), (1.0, 20)):
    for s in (0.01, 100.0):
        G.append((f"amp-h{h}-W{W}-x{s}", base(h, W, s)))
# G5 frozen noise in the average (one realisation per group, shared by its planes)
for h, W in ((0.3, 30), (1.0, 20)):
    for seed in (80051, 80052):
        r = np.random.default_rng(seed)
        G.append(
            (f"noi-h{h}-W{W}-s{seed}", base(h, W) * (1 + 0.01 * r.standard_normal(n)))
        )
rng = np.random.default_rng(8005)
data = np.zeros((nbl * ntime, nchan, 4), np.complex64)
planes = []
for k in range(nbl * 4):
    gi = k * len(G) // (nbl * 4)
    A = G[gi][1]
    v = rng.normal(0, 0.04, (ntime // 2, n))
    vv = np.concatenate([v, -v])
    b, c = divmod(k, 4)
    data[b::nbl, :, c] = (A[None] * (1 + vv)).astype(np.complex64)
    planes.append([b, c, gi])
np.savez(P / "RO.npz", data=data, flag=np.zeros(data.shape, bool))
(P / "RO.json").write_text(json.dumps({"planes": planes, "ngroups": len(G)} | info))
(P / "spec.json").write_text(json.dumps({"groups": [{"name": g[0]} for g in G]}))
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
print(len(G), "groups")
