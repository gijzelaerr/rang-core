#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Issue #458 (README.md here): CASA side, run with the CASA 6.7.6.14 venv's
python; imports no `rang`.

    python xf458_casa.py copy MS FIELD_ID VERSION OUT_MS RECEIPT
        Rows of FIELD_ID from MS (read only) into a new MS by a deep copy of
        the row selection (row order, FIELD_ID and every subtable kept), and
        FLAG / FLAG_ROW from MS.flagversions/flags.VERSION for those rows.
    python xf458_casa.py spec GATE_R RUN ARM SPEC
        The gate's own setjy (casa3b-a-spec.json) or polcal Xf
        (casa3b-b-spec.json) call, with only vis, caltable and the
        gaintable paths changed: ARM "setjy", or a key of ARMS.

The calls then run through examples/oracle_pol.py tasks, as the gate's.
"""

import hashlib
import json
import sys
from pathlib import Path

ORDER = ("K", "G", "B", "Gpol", "Kcross")  # the gate's Xf pre-apply order
# arm -> the pre-applied tables taken from rang; the rest are CASA's
ARMS = {
    "casa": (),
    "B": ("B",),
    "Kcross": ("Kcross",),
    "par": ("K", "G", "Gpol"),
    "rang": ORDER,
    # follow-ups, run only if "par" moves the 853-912 MHz miss
    "K": ("K",),
    "G": ("G",),
    "Gpol": ("Gpol",),
}


def _runs(rows):
    """Contiguous (start, n) runs of sorted row numbers."""
    out, start, prev = [], rows[0], rows[0]
    for r in rows[1:]:
        if r != prev + 1:
            out.append((start, prev - start + 1))
            start = r
        prev = r
    out.append((start, prev - start + 1))
    return out


def copy(ms, field_id, version, out_ms, receipt):
    import numpy as np
    from casatools import table

    field_id = int(field_id)
    tb = table()
    tb.open(ms)
    sub = tb.query(f"FIELD_ID=={field_id}")
    rows = [int(r) for r in sub.rownumbers()]
    ms_rows = tb.nrows()
    new = sub.copy(out_ms, deep=True, valuecopy=True, returnobject=True)
    new.close()
    sub.close()
    tb.close()
    fv = table()
    fv.open(f"{ms}.flagversions/flags.{version}")
    if fv.nrows() != ms_rows:
        raise SystemExit(f"flag version has {fv.nrows()} rows, MS {ms_rows}")
    nt = table()
    nt.open(out_ms, nomodify=False)
    h_new, h_ver = hashlib.sha256(), hashlib.sha256()
    pos = 0
    flagged = total = 0
    for start, n in _runs(rows):
        for s in range(0, n, 2000):
            k = min(2000, n - s)
            f = fv.getcol("FLAG", startrow=start + s, nrow=k)
            fr = fv.getcol("FLAG_ROW", startrow=start + s, nrow=k)
            nt.putcol("FLAG", f, startrow=pos, nrow=k)
            nt.putcol("FLAG_ROW", fr, startrow=pos, nrow=k)
            h_ver.update(np.ascontiguousarray(f).tobytes())
            g = nt.getcol("FLAG", startrow=pos, nrow=k)
            h_new.update(np.ascontiguousarray(g).tobytes())
            flagged += int(g.sum())
            total += g.size
            pos += k
    fv.close()
    nrows = nt.nrows()
    fid = np.unique(nt.getcol("FIELD_ID"))
    scans = np.unique(nt.getcol("SCAN_NUMBER"))
    cols = nt.colnames()
    nt.close()
    rec = {
        "ms": ms, "field_id": field_id, "flag_version": version, "out": out_ms,
        "rows": nrows, "source_rows": len(rows), "row_runs": _runs(rows),
        "field_ids": fid.tolist(), "scans": scans.tolist(), "columns": cols,
        "flag_sha256_version": h_ver.hexdigest(), "flag_sha256_copy": h_new.hexdigest(),
        "flagged_fraction": flagged / total,
    }  # fmt: skip
    Path(receipt).write_text(json.dumps(rec, indent=1) + "\n")
    return 0 if rec["flag_sha256_version"] == rec["flag_sha256_copy"] else 3


def spec(gate_r, run, arm, out):
    gate_r, run = Path(gate_r), Path(run)
    vis = str(run / "h3c286.ms")
    if arm == "setjy":
        (call,) = [c for c in json.loads((gate_r / "casa3b-a-spec.json").read_text())
                   if c["task"] == "setjy" and c["args"]["field"] == "J1331+3030"]  # fmt: skip
        call["args"]["vis"] = vis
    else:
        (call,) = [c for c in json.loads((gate_r / "casa3b-b-spec.json").read_text())
                   if c["task"] == "polcal" and c["args"]["poltype"] == "Xf"]  # fmt: skip
        a = call["args"]
        names = [p.rsplit("/", 1)[-1] for p in a["gaintable"]]
        assert tuple(names) == ORDER, names
        a["vis"] = vis
        a["caltable"] = str(run / "arms" / arm / "Xf")
        a["gaintable"] = [
            str(run / "tables" / ("rang" if n in ARMS[arm] else "casa") / n)
            for n in names
        ]
    Path(out).write_text(json.dumps([call], indent=1) + "\n")
    return 0


if __name__ == "__main__":
    cmd, *args = sys.argv[1:]
    sys.exit({"copy": copy, "spec": spec}[cmd](*args))
