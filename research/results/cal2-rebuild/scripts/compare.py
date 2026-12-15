"""compare.py WORKSTATION NASH REBUILD REBUILD_DET OUT.json: per-file SHA-256 comparison."""

import json
import sys
from pathlib import Path


def load(p):
    out = {}
    for line in Path(p).read_text().splitlines():
        if line.strip():
            h, name = line.split(maxsplit=1)
            out[name.lstrip("*")] = h
    return out


ws, nash, new, det = (load(p) for p in sys.argv[1:5])
rows = []
for name in sorted(set(ws) | set(new) | set(nash)):
    rows.append(
        {
            "file": name,
            "workstation": ws.get(name),
            "nash_copy": nash.get(name),
            "rebuild": new.get(name),
            "rebuild_det": det.get(name),
            "equal_workstation": ws.get(name) is not None
            and ws.get(name) == new.get(name),
            "deterministic": new.get(name) == det.get(name),
        }
    )
rec = {
    "reference_entries": len(ws),
    "rebuild_files": len(new),
    "equal": sum(r["equal_workstation"] for r in rows),
    "differ": [
        r["file"]
        for r in rows
        if r["workstation"] and r["rebuild"] and not r["equal_workstation"]
    ],
    "missing_in_rebuild": [
        r["file"] for r in rows if r["workstation"] and not r["rebuild"]
    ],
    "extra_in_rebuild": [
        r["file"] for r in rows if r["rebuild"] and not r["workstation"]
    ],
    "not_deterministic": [
        r["file"] for r in rows if r["rebuild"] and not r["deterministic"]
    ],
    "workstation_vs_nash_copy_differ": [
        r["file"] for r in rows if r["workstation"] != r["nash_copy"]
    ],
    "rows": rows,
}
Path(sys.argv[5]).write_text(json.dumps(rec, indent=1) + "\n")
print({k: v for k, v in rec.items() if k != "rows"})
