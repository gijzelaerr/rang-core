import sys

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, cand as C, itertools

items = [
    it
    for it in C.load("c", "d01")
    if it["name"].split(".")[0] in ("c07", "c08", "c10", "c11", "c12", "d01", "c09")
    and it["kind"] == "poly"
    and not it["name"].startswith("c11.OW")
]


def run(label, sched_fn, **kw):
    agg = {}
    tot = 0
    for it in items:
        F = C.template(it["A"], np.ones(len(it["A"]), bool), sched_fn(it["m"]), **kw)
        wv = C.wrong(it, F)
        tot += wv
        b = ".".join(it["name"].split(".")[:2])
        agg[b] = agg.get(b, 0) + wv
    print(
        f"{label:40s} {tot:7d} " + " ".join(f"{k}:{v}" for k, v in agg.items()),
        flush=True,
    )


S = {
    "m3x3": lambda m: [(m, 3)] * 3,
    "L,m3,m3": lambda m: [(1, 1), (m, 3), (m, 3)],
    "L,m3,m3,m3": lambda m: [(1, 1), (m, 3), (m, 3), (m, 3)],
    "mL,m3,m3": lambda m: [(m, 1), (m, 3), (m, 3)],
    "mL,m3,m3,m3": lambda m: [(m, 1), (m, 3), (m, 3), (m, 3)],
    "m2,m3,m3": lambda m: [(m, 2), (m, 3), (m, 3)],
    "mL,m2,m3": lambda m: [(m, 1), (m, 2), (m, 3)],
    "mL,m2,m3,m3": lambda m: [(m, 1), (m, 2), (m, 3), (m, 3)],
    "L,1-3,m3,m3": lambda m: [(1, 1), (1, 3), (m, 3), (m, 3)],
}
for (lab, fn), mask in itertools.product(S.items(), ("fresh", "cum")):
    run(f"{lab} {mask}", fn, mask=mask)
