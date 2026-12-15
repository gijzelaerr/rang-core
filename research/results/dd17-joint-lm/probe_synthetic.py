# SPDX-License-Identifier: MIT
"""DD17 amendment 1 probe (research/dd17-joint-lm.md section 11): iterations
to the 0.99 stop of the numpy reference arms on synthetic data only (the
generator of tests/test_dd9.py, 10 antennas, 4 directions, 2 intervals,
noise 0.05), with the off-axis facet models made to overlap the d0 model by
a factor c. Not a reading set: none of O, B, OB or the real field is used.

    python research/results/dd17-joint-lm/probe_synthetic.py > probe_synthetic.txt
"""

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests"))
import test_dd9 as t

dd9 = t.dd9
CAP = 2000
NANT, NDIR, NTIME, NOISE = 10, 4, 8, 0.05


def problem(c, seed=3):
    sy = t.synthetic(noise=NOISE, seed=seed, ndir=NDIR, nant=NANT, ntime=NTIME)
    rng = np.random.default_rng(seed + 100)
    base = sy["vis"][0] / 2.0
    vis = [sy["vis"][0]] + [
        (np.sqrt(1 - c**2) * v + 0.5 * c * base).astype(np.complex64)
        for v in sy["vis"][1:]
    ]
    g = np.exp(0.1 * rng.normal(size=(sy["nblock"], NANT, NDIR, 2))
               + 0.4j * rng.normal(size=(sy["nblock"], NANT, NDIR, 2)))  # fmt: skip
    blk = sy["tindex"] // dd9.BLOCK
    data = np.zeros_like(sy["data"])
    shape = data.shape[:2]
    for h, corr in enumerate((0, 3)):
        for d in range(NDIR):
            data[..., corr] += (g[blk, sy["a1"], d, h][:, None] * vis[d]
                                * np.conj(g[blk, sy["a2"], d, h])[:, None])  # fmt: skip
        data[..., corr] += NOISE * (
            rng.normal(size=shape) + 1j * rng.normal(size=shape)
        )
    sy["vis"], sy["data"] = vis, data
    S = t.build(sy)
    return dd9.Problem(S, np.arange(S.nblock), [1] * S.ndir)


ARMS = [("J", "default", None), ("GS", "I2", None), ("I3", "I3", None),
        ("LM frozen (step u)", "LM", 1.0), ("LM amended (step u/2)", "LM", 0.5)]  # fmt: skip

print(f"cap {CAP}; iterations to the 0.99 stop (- : not reached)")
print("c    " + "  ".join(f"{a:>22}" for a, _, _ in ARMS))
for c in (0.0, 0.7, 0.9):
    P = problem(c)
    row = []
    for _, variant, alpha in ARMS:
        if alpha is not None:
            dd9.LM_ALPHA = alpha
        r = dd9.run(P, [CAP], variant=variant)
        row.append("-" if r["stopped_at"] is None else str(r["stopped_at"]))
    print(f"{c:<4} " + "  ".join(f"{x:>22}" for x in row), flush=True)
