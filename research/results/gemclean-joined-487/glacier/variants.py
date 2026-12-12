# SPDX-License-Identifier: MIT
"""Issue #487 on glacier: byte-identity of gemclean main against the branch
over the paths the timed modes do not take, on a small cut of stop28's h5.ms
(1024², 3,000 components): 1 and 8 threads, a wide patch (bands inside every
map), an automatic mask, eager tiles. Every FITS is hashed and removed.

    python variants.py ROOT

ROOT holds bin/gemclean-{main,branch}.exe and h5.ms; outputs go in
ROOT/variants and ROOT/variants.jsonl. Run inside a shared heavy_lock hold.
"""

import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

COMMON = [
    *("-size", "1024", "1024", "-scale", "3asec", "-weight", "briggs", "0.5"),
    *("-niter", "3000", "-mgain", "0.9", "-auto-threshold", "3"),
    *("-data-column", "DATA", "-no-update-model-required", "-no-reorder"),
]
IQUV = [
    *("-channels-out", "4", "-join-channels"),
    *("-pol", "IQUV", "-join-polarizations"),
]
IJ8 = ["-channels-out", "8", "-join-channels", "-pol", "I"]
VARIANTS = {
    "iquv-j1": [*IQUV, "-j", "1"],
    "iquv-j8": [*IQUV, "-j", "8"],
    "ij8-j1": [*IJ8, "-j", "1"],
    "ij8-j8": [*IJ8, "-j", "8"],
    "iquv-patch256-j8": [*IQUV, "-patch", "256", "-j", "8"],
    "ij8-patch256-j2": [*IJ8, "-patch", "256", "-j", "2"],
    "iquv-automask-j8": [*IQUV, "-auto-mask", "5", "-j", "8"],
    "ij8-automask-j8": [*IJ8, "-auto-mask", "5", "-j", "8"],
    "iquv-eager-j8": [*IQUV, "-eager-tiles", "-j", "8"],
    "ij8-patch16-j8": [*IJ8, "-patch", "16", "-j", "8"],
}


def run(root: Path, name: str, arm: str) -> dict:
    out = root / "variants" / f"{name}-{arm}"
    (out / "tmp").mkdir(parents=True, exist_ok=True)
    cmd = [
        str(root / "bin" / f"gemclean-{arm}.exe"),
        *("-name", str(out / "img")),
        *COMMON,
        *VARIANTS[name],
        *("-temp-dir", str(out / "tmp")),
        str(root / "h5.ms"),
    ]
    t0 = time.time()
    with open(out / "gemclean.log", "w") as f:
        rc = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT).returncode
    wall = time.time() - t0
    hashes = {}
    for f in sorted(out.glob("img*.fits")):
        hashes[f.name] = hashlib.sha256(f.read_bytes()).hexdigest()
        f.unlink()
    rec = {"variant": name, "arm": arm, "rc": rc, "wall_s": round(wall, 2)}
    try:
        rep = json.loads((out / "img-report.json").read_text())
        one = rep.get("run") or (rep.get("runs") or [None])[0]
        if isinstance(one, dict):
            rec["clean_s"] = one.get("seconds")
            rec["components"] = one.get("components")
            rec["work"] = one.get("work")
    except (OSError, ValueError):
        pass
    rec["fits"] = hashes
    return rec


def main():
    root = Path(sys.argv[1])
    bad = 0
    for name in VARIANTS:
        recs = [run(root, name, arm) for arm in ("main", "branch")]
        same = (
            all(r["rc"] == 0 for r in recs)
            and len(recs[0]["fits"]) > 0
            and recs[0]["fits"] == recs[1]["fits"]
            and recs[0].get("work") == recs[1].get("work")
        )
        bad += not same
        with open(root / "variants.jsonl", "a") as f:
            for r in recs:
                f.write(json.dumps({**r, "identical": same}) + "\n")
        print(
            name,
            "IDENTICAL" if same else "DIFFERENT",
            len(recs[0]["fits"]),
            recs[0].get("components"),
            recs[0]["wall_s"],
            recs[1]["wall_s"],
            flush=True,
        )
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
