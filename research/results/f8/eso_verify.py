import hashlib
import json
import sys
from pathlib import Path

R = Path.home() / "rang-data/outputs/f8-20261128/d/data/eso137-pilot"
m = json.loads((R / "manifest.json").read_text())
bad = 0
for f in m["files"]:
    p = R / f["key"]
    if (
        not p.exists()
        or p.stat().st_size != f["bytes"]
        or hashlib.sha256(p.read_bytes()).hexdigest() != f["sha256"]
    ):
        bad += 1
        print("BAD", f["key"])
print(len(m["files"]), "files,", bad, "bad")
if not bad:
    (R / "verified.ok").write_text(f"{len(m['files'])} files equal manifest.json\n")
sys.exit(bool(bad))
