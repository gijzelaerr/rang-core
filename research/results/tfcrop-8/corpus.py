# Build a cache of probe groups (A, brackets, planes, CASA flags) for scoring
import sys, json, pickle

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, lib8d as L

ro = L.ro
C = "D:/rang/outputs/v8c-tfcrop-20261116/probes"
SETS = [  # (dir, design, arm, kind, maxnpieces)
    (f"{C}/c01", "RO-p1", "p1", "poly", 1),
    (f"{C}/c01", "RO-p3", "p3", "poly", 3),
    (f"{C}/c01", "RO-p7", "p7", "poly", 7),
    (f"{C}/c01", "RO-line", "line", "line", 1),
    (f"{C}/c02", "RO-p1", "p1", "poly", 1),
    (f"{C}/c02", "RO-p7", "p7", "poly", 7),
    (f"{C}/c03", "RO-p1", "p1", "poly", 1),
    (f"{C}/c03", "RO-p7", "p7", "poly", 7),
    (f"{C}/c03", "RO-line", "line", "line", 1),
    (f"{C}/c05", "RO-p3", "p3", "poly", 3),
    (f"{C}/c05", "RO-p7", "p7", "poly", 7),
    (f"{C}/c06", "RO-p2", "p2", "poly", 2),
    (f"{C}/c07", "RO-M8", "M8", "poly", 1),
    (f"{C}/c07", "RO-M32", "M32", "poly", 1),
    (f"{C}/c08", "RO-M8", "M8", "poly", 1),
    (f"{C}/c08", "RO-M32", "M32", "poly", 1),
    (f"{C}/c09", "RO-p1", "p1", "poly", 1),
    (f"{C}/c09", "RO-p7", "p7", "poly", 7),
    (f"{C}/c09", "RO-line", "line", "line", 1),
    (f"{C}/c10", "RO-p7", "p7", "poly", 7),
    (f"{C}/c11", "RO-RS", "RS", "poly", 1),
    (f"{C}/c11", "RO-OW", "OW", "poly", 1),
    (f"{C}/c12", "RO-p1", "p1", "poly", 1),
    (f"{C}/c12", "RO-p7", "p7", "poly", 7),
]


def build(sets, out):
    items = []
    for d, design, arm, kind, m in sets:
        gp = ro.group_planes(d, design, arm)
        for gi, (a, fl) in sorted(gp.items()):
            F, lo, hi, bad = ro.invert(a, fl, 3.0)
            A = a.mean(axis=(0, 1))
            items.append(
                dict(
                    name=f"{d.split('/')[-1]}.{arm}.{gi}",
                    kind=kind,
                    m=m,
                    A=A,
                    lo=lo,
                    hi=hi,
                    a=a.astype(np.float32),
                    fl=np.packbits(fl),
                    shape=fl.shape,
                )
            )
            print(items[-1]["name"], bad, flush=True)
    pickle.dump(items, open(out, "wb"))


if __name__ == "__main__":
    which = sys.argv[1]
    if which == "c":
        build(SETS, "corpus-c.pkl")
    else:  # d-batch: name arm=kind:m ...
        sets = []
        for spec in sys.argv[2:]:
            arm, km = spec.split("=")
            kind, m = km.split(":")
            sets.append((f"{L.ROOT}/{which}", "RO", arm, kind, int(m)))
        build(sets, f"corpus-{which}.pkl")
