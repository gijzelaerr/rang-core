import json
from pathlib import Path

B = Path.home() / "Build/tmp/20261210-madflags-speed"
for r in (1, 2, 3):
    for arm in ("main", "branch"):
        d = B / f"{arm}-{r}"
        if not (d / "bench.json").exists():
            continue
        b = json.loads((d / "bench.json").read_text())
        st = b["stages"]
        s = json.loads((d / "run/selfcal/summary.json").read_text())
        rd = s["fields"][0]["rounds"][0]
        log = (B / f"{arm}-{r}.log").read_text()
        diff = [l for l in log.splitlines() if "differences" in l]
        print(
            arm,
            r,
            "selfcal",
            st["selfcal"]["seconds"],
            "rss",
            st["selfcal"].get("max_rss_gb"),
            "apply",
            round(rd["apply"]["wall_seconds"], 1),
            "solve",
            round(rd["solve"]["wall_seconds"], 1),
            "written",
            rd["solve"]["solver_flags_written"],
            "total",
            b["total_seconds"],
            diff,
        )
