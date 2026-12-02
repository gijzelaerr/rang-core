# SPDX-License-Identifier: MIT
"""Byte identity of the arms of research/p10-fourier-minor.md section 9:
default_identity.py ROOT OUT.json, where ROOT holds default-main/ and default-branch/
(default_arms.sh main, default_arms.sh branch)."""

import hashlib
import json
import sys
from pathlib import Path

root, out = Path(sys.argv[1]), Path(sys.argv[2])
S3 = json.loads(Path(__file__).with_name("s3-hashes.json").read_text())


def hashes(d, prefix="image"):
    return {
        p.name.replace(prefix, "img", 1): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(d.glob("*.fits"))
    }


def equal(a, b):
    a, b = [x if isinstance(x, dict) else hashes(x) for x in (a, b)]
    same = [k for k in b if a.get(k) == b[k]]
    return {"fits": len(b), "identical": len(same), "all": len(same) == len(b) > 0}


m, n = root / "default-main", root / "default-branch"
res = {}
for c in ("final", "image", "3k"):
    res[c] = {
        "switched off = main": equal(n / c / "off-plain", m / c / "off-plain"),
        "gaussian (auto) = main": equal(n / c / "off-gauss", m / c / "off-gauss"),
        "default = explicit on": equal(n / c / "off-default", n / c / "off-explicit"),
        "default = main": equal(n / c / "off-default", m / c / "off-plain"),
    }
f = {k: v for k, v in S3["off1"].items() if k.endswith(".fits")}
g = {k: v for k, v in S3["on1"].items() if k.endswith(".fits")}
res["s3"] = {
    "switched off = archived off1": equal(hashes(n / "s3" / "off-plain"), f),
    "default = archived on1": equal(hashes(n / "s3" / "off-default"), g),
}
out.write_text(json.dumps(res, indent=1) + "\n")
print(json.dumps(res, indent=1))
