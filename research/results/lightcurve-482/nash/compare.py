"""Issue #482: compare the arms' outputs. Usage: compare.py <run root>.

Every file of every run directory is hashed (SHA-256). lightcurve.json is
hashed after removing `seconds` (wall times) and the `ms` path stays (the
same copy in both arms). Prints one line per configuration and a summary
JSON (stdout) with the hashes and the `seconds` of every run."""

import hashlib
import json
import sys
from pathlib import Path

root = Path(sys.argv[1]) / "runs"
summary = {}
ok = True
for run in sorted(p for p in root.iterdir() if p.is_dir()):
    cfg, arm, rep = run.name.split("-")
    files = {}
    seconds = None
    for f in sorted(p for p in run.rglob("*") if p.is_file()):
        data = f.read_bytes()
        if f.name == "lightcurve.json":
            doc = json.loads(data)
            seconds = doc.pop("seconds")
            data = json.dumps(doc, sort_keys=True).encode()
            outside = doc.get("outside_grid_total")
        files[f.relative_to(run).as_posix()] = hashlib.sha256(data).hexdigest()
    summary[run.name] = {
        "files": files,
        "seconds": seconds,
        "outside_grid_total": outside,
    }
for cfg in sorted({k.split("-")[0] for k in summary}):
    runs = {k: v for k, v in summary.items() if k.startswith(cfg + "-")}
    sets = {json.dumps(v["files"], sort_keys=True) for v in runs.values()}
    same = len(sets) == 1
    ok &= same
    n = len(next(iter(runs.values()))["files"])
    print(
        f"{cfg}: {len(runs)} runs, {n} files each, identical: {same}", file=sys.stderr
    )
print(json.dumps(summary, indent=1))
sys.exit(0 if ok else 1)
