import json, sys
from pathlib import Path
B = Path(sys.argv[1]); out = {}
for arm in ["fused-1", "sep-1", "fused-2", "sep-2"]:
    p = B / arm / "bench.json"
    if not p.exists(): continue
    b = json.loads(p.read_text())
    s = json.loads((B / arm / "run/selfcal/summary.json").read_text())
    r = s["fields"][0]["rounds"][0]
    out[arm] = {
        "env": b["env"], "rang_commit": b["rang_commit"], "threads": b["threads"],
        "stages": {k: v["seconds"] for k, v in b["stages"].items()},
        "total_seconds": b.get("total_seconds"),
        "differences": b.get("differences"),
        "selfcal": {"copy": s["input"].get("copy"), "copy_seconds": s["input"].get("copy_seconds"),
                    "image": r["image"]["wall_seconds"], "model": r["model"]["wall_seconds"],
                    "solve": r["solve"]["wall_seconds"], "apply": r["apply"]["wall_seconds"],
                    "final_image": s["fields"][0]["final_image"]["wall_seconds"]},
    }
print(json.dumps(out, indent=1))
