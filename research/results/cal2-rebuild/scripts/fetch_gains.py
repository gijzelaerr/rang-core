"""fetch_gains.py MANIFEST OUT: fetch exactly the manifest's keys (public ratt-public-data, CC BY 4.0)."""

import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path

man, out = json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2])
base = man.get("source", "https://ratt-public-data.s3.af-south-1.amazonaws.com")
t0, tot = time.time(), 0
for f in man["files"]:
    p = out / f["key"]
    if p.is_file() and p.stat().st_size == f["bytes"]:
        continue
    p.parent.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256()
    with (
        urllib.request.urlopen(f"{base}/{f['key']}", timeout=300) as r,
        open(p, "wb") as o,
    ):
        for b in iter(lambda: r.read(1 << 20), b""):
            h.update(b)
            o.write(b)
    tot += p.stat().st_size
    if h.hexdigest() != f["sha256"]:
        sys.exit("sha256 mismatch " + f["key"])
print("fetched bytes", tot, "seconds", round(time.time() - t0, 1))
