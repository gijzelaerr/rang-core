# SPDX-License-Identifier: MIT
"""Replay the multiscale caches' access trace of one run under other budgets
(research/p10-fourier-minor.md 9.7): cache_sim.py TRACE OUT.json.

TRACE holds lines `TRACE <cache> <scale> <miss>` (C: convolver, T: twice-convolved
PSF set, S: 2n shape spectrum), printed by a temporary build at every
`Cache::reserve`. A convolver access right after a twice-convolved miss of the same
scale happens only on that miss, so the replay makes it conditional. Costs per
build and bytes per item are S3's (4,096^2, 4 channels, the widest convolver)."""

import itertools
import json
import sys
from pathlib import Path

COST = {"C": 0.027, "T": 0.183, "S": 0.08}  # s per build, from the traced run
SIZE = {"C": 184.4e6, "T": 536.9e6, "S": 268.5e6}  # bytes per item
CURRENT = {"C": 2, "T": 1, "S": 1}  # -multiscale-cache-gb 1: 0.5 GiB per cache


def load(path):
    ev = [
        ln.split()[1:]
        for ln in Path(path).read_text().splitlines()
        if ln.startswith("TRACE")
    ]
    seq, i = [], 0
    while i < len(ev):
        k, s, miss = ev[i][0], int(ev[i][1]), ev[i][2] == "1"
        cond = k == "T" and miss and i + 1 < len(ev) and ev[i + 1][:2] == ["C", str(s)]
        seq.append((k, s))
        i += 2 if cond else 1
    return seq


def split(seq, cap, evict="lru"):
    """Three caches with item capacities `cap`; seconds rebuilt and builds."""
    order = {k: [] for k in "CTS"}
    built = dict.fromkeys("CTS", 0)

    def use(k, s):
        o = order[k]
        hit = s in o
        if hit:
            o.remove(s)
        else:
            while len(o) >= cap[k]:
                o.pop(0 if evict == "lru" else -1)
            built[k] += 1
        o.append(s)
        return hit

    for k, s in seq:
        if not use(k, s) and k == "T" and s != 0:
            use("C", s)
    return round(sum(COST[k] * built[k] for k in built), 3), built


def pooled(seq, budget, policy):
    """One byte budget for all three; LRU or GreedyDual-Size (cost per byte)."""
    held, floor, clock, built = {}, 0.0, 0, dict.fromkeys("CTS", 0)

    def prio(k):
        return floor + COST[k] / SIZE[k] * 1e9 if policy == "gds" else clock

    def use(k, s):
        nonlocal floor, clock
        clock += 1
        if (k, s) in held:
            held[(k, s)] = prio(k)
            return True
        built[k] += 1
        while held and sum(SIZE[x[0]] for x in held) + SIZE[k] > budget:
            v = min(held, key=held.get)
            if policy == "gds":
                floor = held[v]
            del held[v]
        held[(k, s)] = prio(k)
        return False

    for k, s in seq:
        if not use(k, s) and k == "T" and s != 0:
            use("C", s)
    return round(sum(COST[k] * built[k] for k in built), 3), built


seq = load(sys.argv[1])
hold = sum(CURRENT[k] * SIZE[k] for k in "CTS")
out = {"accesses": len(seq), "current": split(seq, CURRENT), "budgets": {}}
for name, budget in [("current hold", hold), ("1.5 x cache-gb", 1.5 * 2**30)]:
    fits = [
        dict(zip("CTS", c, strict=True))
        for c in itertools.product(range(1, 9), repeat=3)
        if sum(n * SIZE[k] for n, k in zip(c, "CTS", strict=True)) <= budget
    ]
    best = {
        evict: sorted(((split(seq, c, evict)[0], c) for c in fits), key=lambda x: x[0])[
            :3
        ]
        for evict in ("lru", "mru")
    }
    out["budgets"][name] = {
        "bytes": budget,
        "best splits (seconds, capacities)": best,
        "pooled lru": pooled(seq, budget, "lru"),
        "pooled greedy-dual-size": pooled(seq, budget, "gds"),
    }
text = json.dumps(out, indent=1)
Path(sys.argv[2]).write_text(text + chr(10))
print(text)
