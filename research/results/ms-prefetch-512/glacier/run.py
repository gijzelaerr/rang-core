# SPDX-License-Identifier: MIT
"""Issue #512 on glacier: gemclean main against branch ms-prefetch-512 on
stop28's h5.ms (copied off D:), single-channel Stokes I 2048² with
-multiscale, arms interleaved (the runner of #488).

    python run.py ROOT REPS THREADS SUB

ROOT holds bin/gemclean-{main,branch}.exe and h5.ms; outputs go in ROOT/SUB
and the records in ROOT/SUB.jsonl. Run inside one heavy_lock hold (shared
with THREADS slots for a probe, exclusive for the timing). Modes: `t3`, the
clean to 3 sigma (170,552 components), and `t1`, to 1 sigma or 1,000,000
components (the deep sub-minor loops of the issue).
"""

import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

ARMS = ("main", "branch")
COMMON = [
    "-size",
    "2048",
    "2048",
    "-scale",
    "1.5asec",
    "-weight",
    "briggs",
    "0.5",
    "-niter",
    "1000000",
    "-mgain",
    "0.9",
    "-data-column",
    "DATA",
    "-no-update-model-required",
    "-pol",
    "I",
    "-multiscale",
]
MODES = {
    "t3": ["-auto-threshold", "3"],
    "t1": ["-auto-threshold", "1"],
}


def run(root: Path, out: Path, arm: str, mode: str, threads: str) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    exe = root / "bin" / f"gemclean-{arm}.exe"
    cmd = [
        str(exe),
        "-name",
        str(out / "img"),
        *COMMON,
        *MODES[mode],
        "-j",
        threads,
        str(root / "h5.ms"),
    ]
    t0 = time.time()
    with open(out / "gemclean.log", "w") as f:
        rc = subprocess.run(
            cmd, check=False, stdout=f, stderr=subprocess.STDOUT
        ).returncode
    wall = time.time() - t0
    fits = sorted(out.glob("img*.fits"))
    hashes = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in fits}
    (out / "fits.sha256").write_text("".join(f"{h}  {n}\n" for n, h in hashes.items()))
    rec = {
        "arm": arm,
        "mode": mode,
        "threads": int(threads),
        "rc": rc,
        "wall_s": round(wall, 2),
        "fits": hashes,
    }
    try:
        rep = json.loads((out / "img-report.json").read_text())
        rec["seconds"] = rep["seconds"]
        ms = rep["multiscale"]
        rec["multiscale_seconds"] = ms["seconds"]
        rec["sub_minor_loops"] = ms["sub_minor_loops"]
        rec["components"] = sum(s["components"] for s in ms["scales"])
        rec["positions"] = sum(s["positions"] for s in ms["scales"])
    except (OSError, ValueError, KeyError):
        pass
    return rec


def main():
    root, reps, threads, sub = (
        Path(sys.argv[1]),
        int(sys.argv[2]),
        sys.argv[3],
        sys.argv[4],
    )
    log = root / f"{sub}.jsonl"
    for rep in range(1, reps + 1):
        for mode in MODES:
            for arm in ARMS:
                rec = run(root, root / sub / f"{mode}-{arm}-{rep}", arm, mode, threads)
                rec["rep"] = rep
                rec["at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
                with open(log, "a") as f:
                    f.write(json.dumps(rec) + "\n")
                print(
                    arm,
                    mode,
                    rep,
                    rec["rc"],
                    rec["wall_s"],
                    round(rec.get("multiscale_seconds", {}).get("components", -1), 3),
                    flush=True,
                )


if __name__ == "__main__":
    main()
