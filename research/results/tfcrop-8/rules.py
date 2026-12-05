import pickle, itertools, sys
import numpy as np


def choose(sd, nex, rule, t=None):
    kind = rule[0]
    if kind == "fixed":
        return rule[1] - 1
    if kind == "ratio":
        _, T, kmin, kmax, back = rule
        for k in range(1, kmax):
            if k + 1 >= kmin and sd[k] / sd[k - 1] > T:
                return k - back
        return kmax - 1
    if kind == "conv":
        _, kmax = rule
        for k in range(1, kmax):
            if nex[k] == nex[k - 1]:
                return k - 1
        return kmax - 1
    if kind == "absd":
        _, T, kmin, kmax, back, ref = rule
        for k in range(1, kmax):
            if k + 1 >= kmin and abs(sd[k - 1] - sd[k]) < T * ref:
                return k - back
        return kmax - 1


def pick(t, r):
    if r[0] == "absd":
        r = r[:5] + (t[r[5]],)
    return choose(t["sd"], t["nex"], r)


rules0 = [("fixed", k) for k in range(1, 8)] + [("conv", k) for k in range(3, 8)]
rules0 += [
    ("ratio", T, kmin, kmax, b)
    for T in (0.8, 0.85, 0.9, 0.95, 0.98)
    for kmin in (2, 3)
    for kmax in (5, 6, 7)
    for b in (0, 1)
]
rules = list(rules0) + [
    ("absd", T, kmin, kmax, b, rf)
    for T in (0.0005, 0.001, 0.002, 0.005, 0.01, 0.02)
    for kmin in (2, 3)
    for kmax in (5, 6)
    for b in (0, 1)
    for rf in ("am", "med")
]
arm = sys.argv[1]
sets = {s: pickle.load(open(f"tab-{s}-{arm}.pkl", "rb")) for s in sys.argv[2:]}
res = []
for r in rules:
    row = {}
    for s, tab in sets.items():
        sm = sum(t["wr"][pick(t, r)] for t in tab if not t["V"])
        vv = sum(t["wr"][pick(t, r)] for t in tab if t["V"])
        row[s] = (sm, vv)
    res.append((sum(a for a, b in row.values()), r, row))
res.sort(key=lambda z: z[0])
for z in res[:15]:
    print(z)
print("fixed3:", [z for z in res if z[1] == ("fixed", 3)])
