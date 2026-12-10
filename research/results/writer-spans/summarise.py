# SPDX-License-Identifier: MIT
"""Tables of the writer-spans runs (nash): per arm the stage walls and peak
RSS from bench.json, the phase seconds from <arm>.phases.jsonl, and the
branch arms' `differences`. Usage: python3 summarise.py <run root>."""

import json
import sys
from pathlib import Path

R = Path(sys.argv[1])
for lane, stages in (("smoke", None), ("cal", None)):
    rows = []
    for arm in sorted(R.glob(f"{lane}-[mb][0-9]/bench.json")):
        name = arm.parent.name
        b = json.loads(arm.read_text())
        ph = {}
        pf = R / f"{name}.phases.jsonl"
        if pf.exists():
            for line in pf.read_text().splitlines():
                rec = json.loads(line)
                ph[rec["argv"][0]] = rec["seconds"]
        walls = {s: r["seconds"] for s, r in b["stages"].items()}
        rss = {s: r.get("max_rss_gb") for s, r in b["stages"].items()}
        f = ph.get("flag", {})
        a = ph.get("apply", {})
        rows.append(
            {
                "arm": name,
                "commit": b.get("rang_commit"),
                "walls": walls,
                "flag_write_rows": f.get("write_rows"),
                "flag_putcol_FLAG": f.get("putcol:FLAG"),
                "flag_kernel": f.get("kernel"),
                "flag_version_save": f.get("version_save"),
                "apply_putcol_FLAG": a.get("putcol:FLAG"),
                "apply_putcol_CORRECTED_DATA": a.get("putcol:CORRECTED_DATA"),
                "rss": rss,
                "differences": b.get("differences"),
            }
        )
    for r in rows:
        print(json.dumps(r))
