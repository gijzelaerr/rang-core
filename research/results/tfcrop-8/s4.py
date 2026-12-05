import sys

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, cand as C, itertools

sel = sys.argv[1].split(",")
items = [it for it in C.load("c", "d01") if ".".join(it["name"].split(".")[:2]) in sel]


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


P = {
    "mmm": lambda m: (m, m, m),
    "1mm": lambda m: (1, m, m),
    "h,m,m": lambda m: (max(1, m // 2), m, m),
    "1,h,m": lambda m: (1, max(1, (m + 1) // 2), m),
    "2mm": lambda m: (min(2, m), m, m),
    "1,1,m": lambda m: (1, 1, m),
}
for lab, pf in P.items():
    for ov in (1, 0):
        run(
            f"{lab} ov={ov}",
            lambda m, pf=pf: [(p, d) for p, d in zip(pf(m), (2, 3, 3))],
            mask="cum",
            ov=ov,
        )
