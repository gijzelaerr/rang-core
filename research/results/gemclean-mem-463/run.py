"""Issue #463 driver: gemclean's memory estimate against its peak working set,
per image side and thread count, on the gemclean_memlimit test's MS.

    python run.py GEMCLEAN_EXE MS OUT_DIR --sides 256 512 1024 --threads 1 2 4 8 16 --reps 5

Each run is the bound test's argv (core/tests/gemclean_memlimit.rs: Briggs 0,
2asec, -wgridder-accuracy 1e-4 so single precision, -auto-threshold 3) with
-size, -j and -memory-limit 1000 (estimate, never a refusal). The cases run one
at a time, interleaved (rep outermost), so drift falls on every cell alike.
One JSON line per run goes to OUT_DIR/runs.jsonl: the estimate's phases
(raw, before the margin), E, the inputs, peak_memory_bytes (the peak working
set; the tool of research/gemclean-memlimit.md section 3), the report's
per-phase heap and working-set figures, and the SHA-256 of every FITS.
The run directories are deleted after each run (only the FITS hashes are kept).
"""

import argparse
import hashlib
import json
import shutil
import subprocess
import time
from pathlib import Path


def argv(exe, ms, name, side, threads):
    return [
        exe,
        "-name", str(name),
        "-size", str(side), str(side), "-scale", "2asec",
        "-weight", "briggs", "0", "-niter", "100000", "-mgain", "0.9",
        "-auto-threshold", "3", "-wgridder-accuracy", "1e-4",
        "-data-column", "DATA", "-no-update-model-required",
        "-j", str(threads),
        "-memory-limit", "1000",
        str(ms),
    ]  # fmt: skip


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("exe")
    ap.add_argument("ms")
    ap.add_argument("out")
    ap.add_argument("--sides", type=int, nargs="+", default=[256, 512, 1024])
    ap.add_argument("--threads", type=int, nargs="+", default=[1, 2, 4, 8, 16])
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--tag", default="")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    log = out / "runs.jsonl"
    for rep in range(a.reps):
        for side in a.sides:
            for t in a.threads:
                d = out / f"run-{side}-j{t}-r{rep}"
                d.mkdir(parents=True, exist_ok=True)
                t0 = time.time()
                p = subprocess.run(
                    argv(a.exe, a.ms, d / "g", side, t), capture_output=True, text=True
                )
                wall = time.time() - t0
                rec = {"tag": a.tag, "side": side, "threads": t, "rep": rep}
                rec["rc"] = p.returncode
                rec["wall_s"] = round(wall, 2)
                if p.returncode != 0:
                    rec["log"] = (p.stdout + p.stderr)[-2000:]
                else:
                    r = json.loads((d / "g-report.json").read_text(encoding="utf-8"))
                    e = r["memory_estimate"]
                    rec["estimate_bytes"] = e["bytes"]
                    rec["model"] = {ph["phase"]: ph["bytes"] for ph in e["phases"]}
                    rec["inputs"] = e["inputs"]
                    rec["peak_memory_bytes"] = r["peak_memory_bytes"]
                    rec["memory_phases"] = (r.get("memory") or {}).get("phases")
                    rec["fits"] = {
                        f.name: hashlib.sha256(f.read_bytes()).hexdigest()
                        for f in sorted(d.glob("*.fits"))
                    }
                with log.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(rec) + "\n")
                print(
                    side,
                    t,
                    rep,
                    p.returncode,
                    rec.get("peak_memory_bytes"),
                    rec.get("estimate_bytes"),
                    flush=True,
                )
                shutil.rmtree(d)


if __name__ == "__main__":
    main()
