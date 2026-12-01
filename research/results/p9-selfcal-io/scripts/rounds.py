# SPDX-License-Identifier: MIT
"""Per-round selfcal timings of P9's dev_bench arms (research/p9-selfcal-io.md)."""

import json
import sys
from pathlib import Path

B = Path("D:/rang/tmp/20261201-p9")
for arm in sys.argv[1:]:
    d = json.loads((B / arm / "bench.json").read_text())
    s = json.loads((B / arm / "run/selfcal/summary.json").read_text())
    parts = []
    for r in s["fields"][0]["rounds"]:
        m = r["model"]
        model = m.get("wall_seconds", m.get("setup_seconds"))
        parts.append(
            f"r{r['round']} img {r['image']['wall_seconds']:.1f} model {model:.2f} "
            f"solve {r['solve']['wall_seconds']:.2f} "
            f"(predict {m.get('predict_seconds', 0):.2f}) "
            f"apply {r['apply']['wall_seconds']:.2f}"
        )
    final = s["fields"][0]["final_image"]["wall_seconds"]
    print(
        f"{arm}: stage {d['stages']['selfcal']['seconds']} final {final:.1f} | "
        + " | ".join(parts),
        "diffs",
        d.get("differences"),
    )
