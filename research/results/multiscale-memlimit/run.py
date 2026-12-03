# SPDX-License-Identifier: MIT
"""One gemclean run of research/multiscale-memlimit.md: the settings of
p10-fourier-minor 7.2, with the options after `--` appended, its log, the
SHA-256 of every FITS file (written to NAME/record.json) and the FITS deleted.

    run.py EXE MS NAME [--keep] -- OPTION ...

Runs of one name prefix are compared with compare.py."""

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

BASE = (
    "-weight briggs 0.5 -scale 3asec -niter 1000000 -mgain 0.9 -auto-threshold 3.0 "
    "-join-channels -fit-spectral-pol 2 -auto-mask 5.0 -multiscale "
    "-data-column CORRECTED_DATA -field 3 -no-update-model-required -memory-report"
).split()


def sha(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


cut = sys.argv.index("--")
p = argparse.ArgumentParser()
p.add_argument("exe")
p.add_argument("ms")
p.add_argument("name", type=Path)
p.add_argument("--keep", action="store_true")
a = p.parse_args(sys.argv[1:cut])
a.name.mkdir(parents=True)
argv = [a.exe, "-name", str(a.name / "img"), *BASE, *sys.argv[cut + 1 :], a.ms]
t = time.time()
with open(a.name / "log.txt", "w") as log:
    rc = subprocess.run(argv, stdout=log, stderr=subprocess.STDOUT).returncode
text = (a.name / "log.txt").read_text()
report = a.name / "img-report.json"
r = json.loads(report.read_text()) if report.exists() else {}
fits = sorted(a.name.glob("*.fits"))
lines = [s for s in text.splitlines() if "memory estimate" in s or "memory limit" in s]
lines += [s for s in text.splitlines() if "multiscale memory" in s or "estimated" in s]
lines += [s for s in text.splitlines() if "heap at its highest" in s]
out = {
    "argv": argv,
    "exe_sha256": sha(a.exe),
    "exit": rc,
    "wall_seconds": round(time.time() - t, 1),
    "peak_memory_bytes": r.get("peak_memory_bytes"),
    "memory_estimate": r.get("memory_estimate"),
    "heap_peak_by_phase": {
        q["label"]: q["heap_peak_bytes"]
        for q in (r.get("memory") or {}).get("phases", [])
    },
    "lines": lines,
    "components": sum(s["components"] for s in r["multiscale"][0]["scales"]) if r else None,
    "major_cycles": len(r["run"]["cycles"]) if r and r["run"] else None,
    "multiscale": {
        k: v for k, v in r["multiscale"][0].items() if k not in ("scales", "dropped")
    }
    if r
    else None,
    "timings": r.get("run") and r["run"].get("timings", r["run"].get("seconds")),
    "fits_sha256": {f.name: sha(f) for f in fits},
}
(a.name / "record.json").write_text(json.dumps(out, indent=1) + "\n")
if not a.keep:
    for f in fits:
        f.unlink()
peak = (out["peak_memory_bytes"] or 0) / 2**30
print(a.name.name, "exit", rc, "wall", out["wall_seconds"], f"peak {peak:.2f} GiB")
print("\n".join(lines))
sys.exit(0 if rc in (0, 2) else rc)
