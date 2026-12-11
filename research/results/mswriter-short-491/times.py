"""times.py <arm-dir>...: stage wall times and the writer's read/write counts."""

import json
import sys
from pathlib import Path

for a in map(Path, sys.argv[1:]):
    b = json.loads((a / "bench.json").read_text())
    st = b["stages"]
    parts = []
    for name, rec in (
        st.items() if isinstance(st, dict) else [(r.get("stage"), r) for r in st]
    ):
        parts.append(f"{name} {rec.get('seconds', rec.get('wall_seconds', 0)):.1f}")
    print(
        a.name,
        f"total {b.get('total_seconds', 0):.1f}",
        "|",
        ", ".join(parts),
        "| commit",
        b.get("rang_commit"),
        "| diffs",
        len(b.get("differences", [])),
    )
