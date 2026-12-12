# SPDX-License-Identifier: MIT
"""Issue #512 on glacier: prefetch-distance sweep on stop28's h5.ms, arms
interleaved. Arm `main` is bin/gemclean-main.exe; arm `d<N>` is the probe
binary (bin/gemclean-probe.exe, sweep-probe.patch on main) with the
distance N read from RANG_PROBE512 (the kernel value N positions ahead;
`d0` prefetches the value about to be read, it is not "off").

    python sweep.py ROOT REPS THREADS SUB MODES ARMS

e.g. `sweep.py ROOT 3 4 sweep-j4 t1 main,d4,d8,d16,d32,d64,d128`. Records
in ROOT/SUB.jsonl.
"""

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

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
    exe = (
        root / "bin" / ("gemclean-main.exe" if arm == "main" else "gemclean-probe.exe")
    )
    env = dict(os.environ)
    if arm != "main":
        env["RANG_PROBE512"] = arm[1:]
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
            cmd, check=False, stdout=f, stderr=subprocess.STDOUT, env=env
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
    modes, arms = sys.argv[5].split(","), sys.argv[6].split(",")
    log = root / f"{sub}.jsonl"
    for rep in range(1, reps + 1):
        for mode in modes:
            for arm in arms:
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
