# SPDX-License-Identifier: MIT
"""The figures of research/p10-fourier-minor.md 9.4 from the arms of merged_arms.sh:
merged_collect.py ROOT OUT.json (default_identity.py's `equal`, p10_score.py's scores)."""

import json
import subprocess
import sys
from pathlib import Path

root, out = Path(sys.argv[1]), Path(sys.argv[2])
here = Path(__file__).parent
G = 2**30


def call(*args):
    done = subprocess.run(
        [sys.executable, *map(str, args)], capture_output=True, text=True, check=True
    )
    return json.loads(done.stdout)


def score(off, on, name):
    return call(here / "p10_score.py", off, on, name)


def memory(report):
    r = json.loads(report.read_text())
    e = (r.get("memory_estimate") or {}).get("gib")
    m = r["peak_memory_bytes"] / G
    return {"M": round(m, 3), "E": e, "E/M": e and round(e / m, 4)}


res = {"identity": call(here / "default_identity.py", root, root / "identity.json")}
res["score"], res["memory"] = {}, {}
for c in ("final", "image", "3k", "s3"):
    d = root / "default-branch" / c
    res["score"][c] = score(d / "off-plain", d / "off-default", "image")
for d in sorted(root.glob("default-*/*/off-*")):
    if (d / "image-report.json").exists():
        key = d.relative_to(root).as_posix()
        res["memory"][key] = memory(d / "image-report.json")
for arm in ("smoke-off", "smoke-default", "sky-default"):
    b = json.loads((root / arm / "bench.json").read_text())
    res[arm] = b["differences"]
for part in ("image", "selfcal"):
    off = root / "sky-off" / "run" / part
    on = root / "sky-default" / "run" / part
    for r in sorted(off.rglob("image-report.json")):
        d = r.parent.relative_to(off)
        res["score"][f"sky {part} {d.as_posix()}"] = score(off / d, on / d, "image")
res["runs"] = {}
archive = json.loads((here.parent / "multiscale-memlimit" / "records.json").read_text())
for r in sorted([*root.glob("mem/*/record.json"), *root.glob("k8/*/record.json")]):
    v = json.loads(r.read_text())
    key = r.parent.relative_to(root).as_posix()
    e = (v["memory_estimate"] or {}).get("gib")
    m = (v["peak_memory_bytes"] or 0) / G
    res["runs"][key] = {
        "exit": v["exit"],
        "wall": v["wall_seconds"],
        "exe": v["exe_sha256"][:8],
        "M": round(m, 3),
        "E": e,
        "E/M": e and m and round(e / m, 4),
        "components": v["components"],
        "lines": v["lines"],
        "fits": v["fits_sha256"],
    }
    f = v["fits_sha256"]
    for other, w in archive.items():
        if f and w.get("fits_sha256") == f:
            res["runs"][key].setdefault("equal archived", []).append(other)
res["score"]["k8"] = score(root / "k8" / "off", root / "k8" / "default", "img")
k = {a: res["runs"][f"k8/{a}"]["fits"] for a in ("main", "off", "default")}
res["k8 off = main"] = [
    sum(k["off"][f] == v for f, v in k["main"].items()),
    len(k["main"]),
]
out.write_text(json.dumps(res, indent=1) + "\n")
