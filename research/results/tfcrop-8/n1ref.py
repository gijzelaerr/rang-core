# n1.py CFG ARMS... : V8's N1 probe (b05/b04; labelled probe, already seen) through rang.tfcrop.plane with a candidate
import json, sys

sys.path.insert(0, "C:/Users/gijsm/Worktrees/rang/tfcrop-8/python")
sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
sys.path.insert(0, "C:/Users/gijsm/Worktrees/rang/tfcrop-8/tools/oracles/casa")
import numpy as np, cand as C
from rang import tfcrop
import tfcrop_probe_eval as pe

cfg = json.loads(sys.argv[1])


def rf(avg, valid, kind, maxnp):
    m = int(maxnp)
    if kind == "line":
        return C.template(
            avg,
            valid,
            [(1, 1)] * cfg.get("nline", 3),
            sm="none",
            mask=cfg.get("linemask", "fresh"),
        )
    return C.template(
        avg,
        valid,
        [(m, d) for d in cfg.get("degs", [2, 3, 3])],
        mask=cfg.get("mask", "cum"),
    )


pass
pass
batches = cfg.get(
    "batches",
    [
        "D:/rang/outputs/v8-tfcrop-20261116/probes/b05",
        "D:/rang/outputs/v8-tfcrop-20261116/probes/b04",
    ],
)
for batch in batches:
    job = json.load(open(batch + "/job.json"))
    for case in job:
        if case["name"] not in sys.argv[2:]:
            continue
        params = dict(case["calls"][0])
        casa = pe.load_flags(f"{batch}/out/{case['name']}.npz")
        got = np.zeros_like(casa)
        eq = n = 0
        for b_, c, _nm, a, nbl in pe.planes(batch, case["name"].split(".")[0]):
            g = tfcrop.plane(a, np.zeros(a.shape, bool), params)
            got[b_::nbl, :, c] = g
            eq += bool(np.array_equal(g, casa[b_::nbl, :, c]))
            n += 1
        tp = int((got & casa).sum())
        print(
            f"{case['name']:12s} planes equal {eq}/{n} CASA {int(casa.sum())} rang {int(got.sum())} P {tp / max(got.sum(), 1):.4f} R {tp / max(casa.sum(), 1):.4f}",
            flush=True,
        )
