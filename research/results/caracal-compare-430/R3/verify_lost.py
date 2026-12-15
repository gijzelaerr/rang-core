"""R3, amendment 6: check that every MS row at the lost-flag dumps is fully flagged.

Usage: python -I verify_lost.py RDB MS FETCH_JSON OUT_JSON [--apply]
Reads the lost dumps from FETCH_JSON, their timestamps from the local RDB (metadata
only), and FLAG of the MS rows at those times (within a quarter dump); FLAG_ROW is
reported, not required (mvftoms does not set it). As a
control it reports the flagged fraction of the neighbouring dumps (index +/- 1 that are
not lost). With --apply, rows whose FLAG is not all true get FLAG and FLAG_ROW set, and
the check is repeated. Writes OUT_JSON.
"""

import json
import sys
from pathlib import Path

import katdal
import numpy as np
from casacore.tables import table

rdb, ms, fetch_json, out = sys.argv[1:5]
apply = "--apply" in sys.argv
lost = json.loads(Path(fetch_json).read_text())["lost"]
dumps = sorted({int(p.rsplit("/", 1)[-1].split("_")[0]) for p in lost})
d = katdal.open(rdb)
ts = d.timestamps + 3506716800.0  # Unix seconds -> MS TIME (MJD seconds)
half = d.dump_period / 4
nbrs = sorted({j for i in dumps for j in (i - 1, i + 1)} - set(dumps))


def check(t, idx, write=False):
    times = t.getcol("TIME")
    res = {}
    for i in idx:
        rows = np.nonzero(np.abs(times - ts[i]) < half)[0]
        if rows.size == 0:
            res[i] = {"rows": 0}
            continue
        f = np.concatenate([t.getcol("FLAG", int(r0), int(n)) for r0, n in runs(rows)])
        fr = np.concatenate(
            [t.getcol("FLAG_ROW", int(r0), int(n)) for r0, n in runs(rows)]
        )
        full = bool(
            f.all()
        )  # amendment 6: FLAG true for every baseline, channel, correlation
        if write and not full:
            for r0, n in runs(rows):
                t.putcol(
                    "FLAG",
                    np.ones_like(t.getcol("FLAG", int(r0), int(n))),
                    int(r0),
                    int(n),
                )
                t.putcol("FLAG_ROW", np.ones(int(n), bool), int(r0), int(n))
        res[i] = {
            "rows": int(rows.size),
            "flagged": float(f.mean()),
            "flag_row": float(fr.mean()),
            "full": full,
        }
    return res


def runs(rows):
    """Contiguous (start, length) runs of sorted row numbers."""
    out, s, p = [], rows[0], rows[0]
    for r in rows[1:]:
        if r != p + 1:
            out.append((s, p - s + 1))
            s = r
        p = r
    out.append((s, p - s + 1))
    return out


t = table(ms, readonly=not apply, ack=False)
first = check(t, dumps, write=apply)
applied = [i for i, v in first.items() if v.get("rows") and not v["full"]]
final = check(t, dumps) if apply and applied else first
control = check(t, nbrs)
t.close()
present = [i for i, v in final.items() if v.get("rows")]
rec = {
    "ms": ms,
    "lost_dumps": len(dumps),
    "in_ms": len(present),
    "absent_from_ms": [i for i, v in final.items() if not v.get("rows")],
    "rows_checked": sum(final[i]["rows"] for i in present),
    "all_fully_flagged": bool(present) and all(final[i]["full"] for i in present),
    "explicitly_flagged": applied if apply else [],
    "not_full_before": [i for i, v in first.items() if v.get("rows") and not v["full"]],
    "control_neighbours": len([i for i in control if control[i].get("rows")]),
    "control_mean_flagged": float(
        np.mean([v["flagged"] for v in control.values() if v.get("rows")])
    ),
    "per_dump": {str(k): v for k, v in final.items()},
}
Path(out).write_text(json.dumps(rec, indent=1))
print(json.dumps({k: v for k, v in rec.items() if k != "per_dump"}))
sys.exit(0 if rec["all_fully_flagged"] else 1)
