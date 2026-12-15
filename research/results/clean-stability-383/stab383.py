# SPDX-License-Identifier: MIT
"""Issue #383 check (research/clean-stability-383.md section 3).

    python stab383.py make RUN            # RUN/sky.ms and RUN/noise.ms
    python stab383.py c0 RUN              # A = 0, K = 3: identical
    python stab383.py c1 RUN              # one seed twice, -j 1 and -j 4
    python stab383.py c2 RUN CASE         # CASE: sky|noise x plain|ms, K = 8
    python stab383.py collect RUN OUT.json

Run with the repo's `python/` on PYTHONPATH and an extension built from the
branch.
"""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "pb-alpha-167"))
import sim167
from rang import stability

SEED = 383
BASE = [
    "-size", "1024", "1024", "-scale", "8asec", "-taper-gaussian", "30asec",
    "-weight", "briggs", "0", "-channels-out", "8", "-join-channels",
    "-niter", "20000", "-mgain", "0.9", "-auto-threshold", "3",
    "-data-column", "DATA",
]  # fmt: skip
SETTINGS = {"plain": [], "ms": ["-auto-mask", "5", "-multiscale"]}


def make(run):
    run = Path(run)
    run.mkdir(parents=True, exist_ok=True)
    sim167.make(SEED, run / "sky.ms")
    flux = sim167.FLUX
    sim167.FLUX = 0.0
    try:
        sim167.make(SEED, run / "noise.ms")
    finally:
        sim167.FLUX = flux


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def c0(run):
    run = Path(run)
    report = stability.run(3, run / "c0", 0.0, [*BASE, str(run / "sky.ms")])
    files = {}
    for n in range(4):
        p = stability.products(run / "c0" / f"run-{n}")
        files[n] = {k: _sha(v) for k, v in p.items() if k in ("image", "model")}
    same = all(files[n] == files[0] for n in files)
    out = {"report": report, "hashes_identical": same,
           "pass": same and report["restored"]["identical"]}  # fmt: skip
    (run / "c0.json").write_text(json.dumps(out, indent=1))
    print("C0", "PASS" if out["pass"] else "FAIL")


def c1(run):
    run = Path(run)
    ms = str(run / "sky.ms")
    hashes = {}
    for label, extra in (
        ("a", []),
        ("b", []),
        ("j1", ["-j", "1"]),
        ("j4", ["-j", "4"]),
    ):
        prefix = run / "c1" / label
        prefix.parent.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ, **{stability.ENV: f"1,{stability.DEFAULT_AMPLITUDE!r}"})
        argv = [sys.executable, "-m", "rang.gemclean", "-name", str(prefix),
                "-no-update-model-required", *extra, *BASE, ms]  # fmt: skip
        with open(f"{prefix}.log", "w") as log:
            subprocess.run(
                argv, env=env, stdout=log, stderr=subprocess.STDOUT, check=True
            )
        p = stability.products(prefix)
        hashes[label] = {k: _sha(v) for k, v in p.items() if k in ("image", "model")}
    same = all(h == hashes["a"] for h in hashes.values())
    (run / "c1.json").write_text(json.dumps({"hashes": hashes, "pass": same}, indent=1))
    print("C1", "PASS" if same else "FAIL")


def c2(run, case):
    run = Path(run)
    data, setting = case.split("-")
    report = stability.run(
        8,
        run / f"c2-{case}",
        stability.DEFAULT_AMPLITUDE,
        [*BASE, *SETTINGS[setting], str(run / f"{data}.ms")],
    )
    print(case, json.dumps({k: report[k] for k in ("model_flux", "restored", "ratio")}))


def collect(run, out):
    run = Path(run)
    result = {
        "c0": json.loads((run / "c0.json").read_text()),
        "c1": json.loads((run / "c1.json").read_text()),
        "c2": {},
    }
    for d in sorted(run.glob("c2-*")):
        rep = json.loads((d / "stability.json").read_text())
        result["c2"][d.name[3:]] = {
            k: rep[k] for k in ("model_flux", "restored", "ratio", "runs")
        }
    result["pass"] = (
        result["c0"]["pass"] and result["c1"]["pass"] and len(result["c2"]) == 4
    )
    Path(out).write_text(json.dumps(result, indent=1))
    print("PASS" if result["pass"] else "FAIL")


if __name__ == "__main__":
    verb = sys.argv[1]
    if verb == "make":
        make(sys.argv[2])
    elif verb == "c0":
        c0(sys.argv[2])
    elif verb == "c1":
        c1(sys.argv[2])
    elif verb == "c2":
        c2(sys.argv[2], sys.argv[3])
    else:
        collect(sys.argv[2], sys.argv[3])
