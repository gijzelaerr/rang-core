import sys

import numpy as np

sys.path.insert(0, "/home/gijs/Worktrees/rang/uhf-gate/python")
from rang import core_ms
from rang.formats import caltable

R = "/home/gijs/rang-data/outputs/uhf-gate-20261126/D/R"
MS = "/home/gijs/rang-data/outputs/uhf-gate-20261126/D/1752418159.ms"
with core_ms.open_table(MS + "/ANTENNA") as t:
    names = [str(n) for n in t.getcol("NAME")]
    pos = t.getcol("POSITION")
r = caltable.read(f"{R}/rang-run/calibrate/K")
c = caltable.read(f"{R}/casa/tables/K")
print(
    "kref",
    r.k_reference_frequency(0),
    c.k_reference_frequency(0),
    "refant",
    r.reference_antenna[:3],
    c.reference_antenna[:3],
)
print(
    "solfreq r",
    np.asarray(r.solution_frequencies(0)).ravel()[[0, -1]],
    "c",
    np.asarray(c.solution_frequencies(0)).ravel()[[0, -1]],
)
d = r.params[:, 0, :].real - c.params[:, 0, :].real  # ns
sc = np.asarray(r.column("SCAN_NUMBER"))
a = np.asarray(r.column("ANTENNA1"))
assert (np.asarray(c.column("ANTENNA1")) == a).all() and (
    np.asarray(c.column("SCAN_NUMBER")) == sc
).all()
cen = pos.mean(0)
dist = np.linalg.norm(pos - cen, axis=1)
for s in np.unique(sc):
    m = sc == s
    for p in range(2):
        x = d[m, p]
        print(
            f"scan {s} pol {p}: mean {x.mean():+.4f} median {np.median(x):+.4f} std {x.std():.4f}  |x-median| med {np.median(abs(x - np.median(x))):.4f} p95 {np.percentile(abs(x - np.median(x)), 95):.4f}"
        )
    # refant delays
print(
    "ref ant rows: casa K at m022(id21)?",
)
ref = 21
for s in np.unique(sc):
    m = (sc == s) & (a == ref)
    print(
        " scan",
        s,
        "rang K ref",
        r.params[m, 0, :].real,
        "casa K ref",
        c.params[m, 0, :].real,
    )
# per antenna table sorted by |d|
rows = []
for i in range(len(a)):
    rows.append(
        (
            float(np.abs(d[i]).max()),
            int(sc[i]),
            names[a[i]],
            float(dist[a[i]]),
            d[i].round(4).tolist(),
            r.params[i, 0, :].real.round(3).tolist(),
            c.params[i, 0, :].real.round(3).tolist(),
        )
    )
rows.sort(reverse=True)
for x in rows[:25]:
    print(x)
# correlation with distance
ad = np.abs(d).max(1)
print("corr |d| vs dist", np.corrcoef(ad, dist[a])[0, 1])
for lo, hi in [(0, 500), (500, 1000), (1000, 3000), (3000, 9000)]:
    m = (dist[a] >= lo) & (dist[a] < hi)
    print(
        f"dist {lo}-{hi} m: n {m.sum()} median|d| {np.median(np.abs(d[m])):.4f} p95 {np.percentile(np.abs(d[m]), 95):.4f}"
    )
np.save("k_diff.npy", d)
