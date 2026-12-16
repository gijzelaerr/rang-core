# SPDX-License-Identifier: MIT
"""#383 section 7, D1: what follows the first differing pick (python
flip383.py REF.picks RUN.picks FIRST_LINE). Per sub-minor loop of cycle 2 the
model each run put there (sum of picked values per scale and pixel), as
sum |diff| / sum |ref| and the largest per-pixel relative difference; the
pick sets; the first difference that is not a pixel pick; cycle 3's first loop."""
import sys
from collections import defaultdict


def rd(p):
    return [line.split() for line in open(p)]


def sums(x, cyc, loop=None, upto=None):
    d = defaultdict(float)
    for i, t in enumerate(x):
        if upto is not None and i >= upto:
            break
        if t[0] == "P" and t[1] == cyc and (loop is None or t[3] == loop):
            d[(t[4], t[5])] += float(t[6])
    return d


def cmpd(da, db, label):
    keys = set(da) | set(db)
    num = sum(abs(da.get(k, 0) - db.get(k, 0)) for k in keys)
    den = sum(abs(v) for v in da.values())
    mx = max(abs(da.get(k, 0) - db.get(k, 0)) / abs(da[k]) if da.get(k) else 1.0 for k in keys)
    print(f"{label}: sum|diff|/sum|ref| {num / den:.3e}, max per-pixel rel {mx:.3e}, pixels {len(keys)}")


a, b, i = rd(sys.argv[1]), rd(sys.argv[2]), int(sys.argv[3])
cmpd(sums(a, "2", upto=i), sums(b, "2", upto=i), "cycle 2 before the flip")
loops = sorted({int(t[3]) for t in a if t[0] == "P" and t[1] == "2"})
for lp in loops:
    if lp >= int(a[i][3]):
        cmpd(sums(a, "2", str(lp)), sums(b, "2", str(lp)), f"cycle 2 loop {lp} (scale {[t[4] for t in a if t[0] == 'L' and t[3] == str(lp)][0]})")
cmpd(sums(a, "2"), sums(b, "2"), "cycle 2 all")
A, B, same = [], [], None
for j in range(i, len(a)):
    if a[j][0] != "P" or b[j][0] != "P":
        break
    A.append(a[j][5])
    B.append(b[j][5])
    if same is None and sorted(A) == sorted(B):
        same = j - i + 1
print(f"flip loop: same pick multiset again after {same} picks; picks in the loop {len(A)}")
pa = {t[5] for t in a if t[0] == "P" and t[1] == "2"}
pb = {t[5] for t in b if t[0] == "P" and t[1] == "2"}
print(f"cycle 2 picks {sum(1 for t in a if t[0] == 'P' and t[1] == '2')} / {sum(1 for t in b if t[0] == 'P' and t[1] == '2')}; pixel sets differ by {len(pa ^ pb)}")
for x, y in zip(a[i:], b[i:]):
    if x[0] != y[0]:
        print("first non-pick difference:", " ".join(x), "|", " ".join(y))
        break
print("cycle 3 first loop:", " ".join([t for t in a if t[0] == "L" and t[1] == "3"][0][:9]), "|", " ".join([t for t in b if t[0] == "L" and t[1] == "3"][0][:9]))
