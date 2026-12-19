# SPDX-License-Identifier: MIT
"""caracal-compare-430 R0s tier 1: per-step wall and CPU from the tier-1 receipts.

Read-only, run on nash (nice 19): `ssh nash 'nice -n 19 python3 -' < seg.py > seg.json`.
Steps come from each run's steps.tsv; CPU is measure.py's own-cores samples (1 s)
integrated over each step. K's phase D (CARACal selfcal, one Stimela run) has no
per-cab boundaries in the tier-1 receipts (the run roots were removed), so it is split
by the samples' RSS: a CubiCal solve holds more than 60 GB; its start is the last
sample before that with RSS below 0.45 GB, its end the first sample after with RSS
below 0.3 GB. On R0's K run (2026-12-14), whose CARACal log has the cab boundaries,
the rule lands 7.4 s, 0.8 s, 11.7 s and 0.6 s from them (R0K_validation in seg.json).
"""

import datetime
import json
from pathlib import Path

B = "/home/gijs/rang-data/outputs/20261217-tier1-430/receipts/"
R0K = "/home/gijs/rang-data/outputs/20261214-caracal-compare-R0/runs/K/measure.json"


def load(path):
    d = json.loads(Path(path).read_text())
    fmt = "%Y-%m-%dT%H:%M:%S%z"
    return d, datetime.datetime.strptime(d["started"], fmt).timestamp()


def cpu(samples, a, b):
    """Own-core seconds over [a, b)."""
    tot, prev = 0.0, None
    for t, _rss, _host, own in samples:
        if a <= t < b:
            tot += own * (t - prev if prev is not None else 1.0)
        prev = t
    return tot


def cubical_windows(samples, a, b):
    xs = [x for x in samples if a <= x[0] < b]
    big = [i for i, x in enumerate(xs) if x[1] > 60e9]
    runs, cur = [], [big[0], big[0]]
    for i in big[1:]:
        if xs[i][0] - xs[cur[1]][0] > 300:
            runs.append(cur)
            cur = [i, i]
        else:
            cur[1] = i
    runs.append(cur)
    out = []
    for i, j in runs:
        while i > 0 and xs[i][1] >= 0.45e9:
            i -= 1
        while j < len(xs) - 1 and xs[j][1] >= 0.3e9:
            j += 1
        out.append((xs[i][0], xs[j][0]))
    return out


res = {}
d, t0 = load(R0K)


def ts(hms):
    when = datetime.datetime.strptime(
        "2026-12-14 " + hms + " +0200", "%Y-%m-%d %H:%M:%S %z"
    )
    return when.timestamp() - t0


res["R0K_validation"] = {
    "detected": cubical_windows(d["samples"], ts("12:49:35"), ts("16:44:54")),
    "log": [(ts("13:02:10"), ts("14:41:48")), (ts("14:52:24"), ts("16:34:11"))],
}
for arm in "KQR":
    for r in (1, 2, 3):
        k = f"r{r}-{arm}"
        d, t0 = load(B + k + "/measure.json")
        s = d["samples"]
        text = Path(B + k + "/steps.tsv").read_text().strip()
        steps = [line.split("\t") for line in text.splitlines()]
        rows = []
        for name, a, b, _rc in steps:
            a = float(a) - t0
            b = float(b) - t0
            if arm == "K" and name == "phase-D":
                w = cubical_windows(s, a, b)
                segs = [
                    ("D: selfcal image iter1 (WSClean) + flag save", a, w[0][0]),
                    ("D: selfcal calibrate iter1 (CubiCal)", w[0][0], w[0][1]),
                    ("D: selfcal image iter2 (WSClean)", w[0][1], w[1][0]),
                    ("D: selfcal calibrate iter2 (CubiCal)", w[1][0], w[1][1]),
                    ("D: selfcal image iter3 (WSClean) + flag save", w[1][1], b),
                ]
                for n, x, y in segs:
                    rows.append((n, round(y - x, 1), round(cpu(s, x, y), 1)))
            else:
                rows.append((name, round(b - a, 1), round(cpu(s, a, b), 1)))
        res[k] = {
            "wall_s": d["wall_s"],
            "cpu_s": d["cpu_s"],
            "peak_rss_gb": d["peak_rss_gb"],
            "neigh_mean": d["neighbour_cores_mean"],
            "neigh_p95": d["neighbour_cores_p95"],
            "started": d["started"],
            "rows": rows,
        }
print(json.dumps(res, indent=1))
