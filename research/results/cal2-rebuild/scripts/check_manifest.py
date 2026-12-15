"""check_manifest.py MANIFEST ROOT OUT.json: SHA-256 of every listed key under ROOT."""

import hashlib
import json
import sys
from pathlib import Path

man, root, out = (
    json.loads(Path(sys.argv[1]).read_text()),
    Path(sys.argv[2]),
    Path(sys.argv[3]),
)
bad, ok = [], 0
for f in man["files"]:
    p = root / f["key"]
    if not p.is_file():
        bad.append({"key": f["key"], "why": "missing"})
        continue
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 22), b""):
            h.update(b)
    if h.hexdigest() != f["sha256"] or p.stat().st_size != f["bytes"]:
        bad.append({"key": f["key"], "why": "sha256 or size"})
    else:
        ok += 1
rec = {"manifest": sys.argv[1], "listed": len(man["files"]), "equal": ok, "bad": bad}
out.write_text(json.dumps(rec, indent=1) + "\n")
print("listed", rec["listed"], "equal", ok, "bad", len(bad))
sys.exit(1 if bad else 0)
