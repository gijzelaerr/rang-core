import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, "/home/gijs/Worktrees/rang/uhf-gate/python")
from rang import core_ms
from rang.formats import caltable

MS = "/home/gijs/rang-data/outputs/uhf-gate-20261126/D/1752418159.ms"
R = "/home/gijs/rang-data/outputs/uhf-gate-20261126/D/R"
with core_ms.open_table(MS + "/SPECTRAL_WINDOW") as t:
    nu = t.getcol("CHAN_FREQ")[0]
Bf = caltable.read(f"{R}/rang-run/calibrate/B").flags.all(
    axis=(0, 2)
)  # channel flagged for all antennas/pols in rang B
Bfa = caltable.read(f"{R}/rang-run/calibrate/B").flags.mean(axis=(0, 2))
for w in ("fcal", "gcal"):
    d = json.loads(Path(f"comp3-{w}.json").read_text())
    c = np.array(d["chan_mean_rel"])
    print(
        w,
        "time-median trend:",
        [round(p["median"], 5) for p in d["per_time"]][:3],
        "...",
    )
    for lo, hi in [
        (544, 571),
        (571, 580),
        (580, 900),
        (900, 925),
        (925, 962),
        (962, 1050),
        (1050, 1088),
    ]:
        m = (nu >= lo * 1e6) & (nu < hi * 1e6)
        print(
            f"  {lo}-{hi} MHz: chans {m.sum()}, B all-flagged chans {int(Bf[m].sum())}, mean B flag frac {Bfa[m].mean():.2f}, mean composite rel {c[m].mean():.4g} max chan {c[m].max():.4g}"
        )
    top = np.argsort(c)[::-1][:400]
    print("  top-400 channels (approx p95+ tail carriers): freq ranges:")
    top = np.sort(top)
    g = np.split(top, np.where(np.diff(top) > 1)[0] + 1)
    for gg in g:
        if gg.size >= 5:
            print(
                f"    ch {gg[0]}-{gg[-1]} {nu[gg[0]] / 1e6:.1f}-{nu[gg[-1]] / 1e6:.1f} MHz n {gg.size} mean rel {c[gg].mean():.3g}; B all-flagged {int(Bf[gg].sum())}"
            )
    # share of cells with rel above p95 coming from B-flagged (interpolated) channels: approximate with channel means
    print(
        "  mean composite rel: B-all-flagged chans",
        c[Bf].mean() if Bf.any() else None,
        "others",
        c[~Bf].mean(),
    )
