# SPDX-License-Identifier: MIT
"""One timed run of research/p10-fourier-minor.md 9.5, inside an exclusive heavy-lock hold
with the GPU lock: timing_arm.py ROOT SET-LABEL (a-off1, b-on2, ...). The run goes through
guard.py (start only with the expected peak + 6 GiB available); the record holds the report's
times, peak and builds, the available memory and the SHA-256 of every FITS, which are deleted."""

import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

import psutil

root, label = Path(sys.argv[1]), sys.argv[2]
kind, arm = label.split("-")
here = Path(__file__).parent
CUT = (
    "-weight briggs 0.5 -scale 3asec -niter 1000000 -mgain 0.9 -auto-threshold 3.0 "
    "-join-channels -fit-spectral-pol 2 -auto-mask 5.0 -multiscale -nmiter 2 "
    "-wgridder-accuracy 1e-4 -data-column CORRECTED_DATA -field 3 -no-update-model-required"
).split()
cut = str(root / "cut3k.ms")
s3 = json.loads((here / "default-argv-s3.json").read_text())
# The options, the MS and the peak in GiB that the guard asks for.
SETS = {
    "a": ("-size 6144 6144 -channels-out 4 -memory-limit 44", CUT, cut, 32),
    "b": ("-size 6144 6144 -channels-out 4 -memory-limit 20", CUT, cut, 20),
    "c": ("", s3[2:-1], s3[-1], 13),
    "d": ("-size 3072 3072 -channels-out 8 -memory-limit 24", CUT, cut, 17),
}
options, base, ms, peak = SETS[kind]
out = root / "runs" / label
out.mkdir(parents=True)
exe = str(root / "gemclean.exe")
argv = [exe, "-name", str(out / "img"), *base, *options.split(), "-j", "16"]
argv += [] if arm.startswith("on") else ["-no-multiscale-fourier-resync"]
argv.append(ms)


def host():
    """Available GiB, and the GiB paged in and out since boot (all hard faults, file maps too)."""
    q = (
        "$m = Get-CimInstance Win32_PerfRawData_PerfOS_Memory; "
        "'{0} {1}' -f $m.PagesInputPersec, $m.PagesOutputPersec"
    )
    done = subprocess.run(
        ["powershell", "-NoProfile", "-Command", q], capture_output=True, text=True
    )
    paged = [int(v) * 4096 / 2**30 for v in done.stdout.split()]
    return [psutil.virtual_memory().available / 2**30, *paged]


guard = here.parent / "gemclean-mem-loop" / "guard.py"
load = psutil.cpu_percent(interval=2)
before = host()
t = time.time()
with open(out / "log.txt", "w") as log:
    rc = subprocess.run(
        [sys.executable, str(guard), str(out / "guard.jsonl"), str(peak), "--", *argv],
        stdout=log,
        stderr=subprocess.STDOUT,
    ).returncode
wall = time.time() - t
after = host()
memory = {
    "available_before_after_gib": [round(before[0], 2), round(after[0], 2)],
    "paged_in_out_gib": [
        round(b - a, 2) for a, b in zip(before[1:], after[1:], strict=True)
    ],
}
print(label, json.dumps(memory), flush=True)
if rc == 0:
    r = json.loads((out / "img-report.json").read_text())
    m = r["multiscale"][0] if isinstance(r["multiscale"], list) else r["multiscale"]
    fits = sorted(out.glob("*.fits"))
    digest = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in fits}
    record = {
        "argv": argv,
        "exe_sha256": hashlib.sha256(Path(exe).read_bytes()).hexdigest(),
        "start": time.strftime("%FT%T", time.localtime(t)),
        "cpu_percent_before": load,
        "host_memory": memory,
        "process_wall": round(wall, 1),
        "report_seconds": r["seconds"],
        "run_seconds": r["run"]["seconds"],
        "components": r["run"]["components"],
        "major_cycles": r["run"]["major_cycles"],
        "peak_memory_bytes": r["peak_memory_bytes"],
        "estimate_gib": (r.get("memory_estimate") or {}).get("gib"),
        "multiscale": {k: v for k, v in m.items() if k not in ("scales", "dropped")},
        "guard": json.loads((out / "guard.jsonl").read_text().splitlines()[-1]),
        "lines": [
            s
            for s in (out / "log.txt").read_text().splitlines()
            if s.startswith(("memory estimate", "multiscale memory"))
        ],
        "fits_sha256": digest,
    }
    (out / "record.json").write_text(json.dumps(record, indent=1) + "\n")
    for f in fits:
        f.unlink()
print(label, "rc", rc, f"wall {wall:.1f} s", flush=True)
sys.exit(rc)
