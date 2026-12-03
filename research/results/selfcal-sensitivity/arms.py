# SPDX-License-Identifier: MIT
"""Perturbed final images for research/selfcal-sensitivity.md (issue #68).

    arms.py BENCH_OUT RUNS_DIR ARM [ARM ...] [--stage final|image] [--extra "-multiscale-gain 0.19"]
            [--suffix TEXT] [--argv-json FILE --ms MS]

ARM is `off` (the command as it is), `unit` (a sidecar of unit gains),
`G:<a>:<seed>` (antenna phases, per antenna and correlation, uniform in +-a/2,
applied on reading with GeMClean's `-apply-diagonal-gains`, float64 gains on the
complex64 data) or `V:<a>:<seed>` (every CORRECTED_DATA cell times 1 + a u, u
uniform in the complex unit square, written into a copy of the MS, read back, and
the copy restored), `W` (the column read and written back) or `col:<MS>` (the
column CORRECTED_DATA of another MS with the same rows and flags).
BENCH_OUT is a `tools/dev_bench.py --keep` directory."""

import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from rang import cal_selfcal, core_ms, core_ms_write

p = argparse.ArgumentParser()
p.add_argument("bench", type=Path)
p.add_argument("runs", type=Path)
p.add_argument("arms", nargs="+")
p.add_argument("--stage", default="final")
p.add_argument("--extra", default="")
p.add_argument("--suffix", default="")
p.add_argument("--argv-json", type=Path)
p.add_argument("--ms", type=Path)
p.add_argument("--python", default=sys.executable)
p.add_argument("--threads", default="16")
p.add_argument(
    "--exe", help="a gemclean built with diag.diff; its loops go to loops.txt"
)
a = p.parse_args()
a.runs.mkdir(parents=True, exist_ok=True)
ms = a.ms or next(a.bench.glob("*.ms"))
if a.argv_json:
    argv0 = json.loads(a.argv_json.read_text())
else:
    s = json.loads((a.bench / "run" / "selfcal" / "summary.json").read_text())
    f = s["fields"][0]
    argv0 = (f["final_image"] if a.stage == "final" else f["rounds"][0]["image"])[
        "argv"
    ]
argv0 = argv0[argv0.index("-name") :]
column = (
    argv0[argv0.index("-data-column") + 1]
    if "-data-column" in argv0
    else "CORRECTED_DATA"
)


class Ones:
    """What `write_row_gains` reads of a solution: one bin, unit amplitude."""

    def __init__(self, phase, nrows, nchan):
        self.rows = np.arange(nrows)
        self.time_bin = np.zeros(nrows, np.int64)
        self.freq_bin = np.zeros(nchan, np.int64)
        g = np.zeros((1, 1, len(phase), 2, 2), complex)
        g[0, 0, :, 0, 0] = np.exp(1j * phase[:, 0])
        g[0, 0, :, 1, 1] = np.exp(1j * phase[:, 1])
        self.g = g

    def gains_2x2(self):
        return self.g

    def valid(self):
        return np.ones(self.g.shape[:3], bool)


def shape(ms):
    with core_ms.open_table(ms) as t:
        nrows = t.nrows
        cell = t.getcol("FLAG", 0, 1).shape[1:]
        na = 1 + max(int(t.getcol(c).max()) for c in ("ANTENNA1", "ANTENNA2"))
    return nrows, cell[0], na


def rewrite(src, dst, change):
    with core_ms.open_table(src) as s:
        t = core_ms_write.open_table(dst, readonly=False)
        n = s.nrows
        for start in range(0, n, 4032):
            v = s.getcol(column, start, min(4032, n - start))
            t.putcol(column, np.asarray(change(v), np.complex64), start, len(v))
        t.flush()
        t.close()


def copy_of(ms):
    dst = a.runs / "copy.ms"
    if not dst.exists():
        shutil.copytree(ms, dst)
    return dst


for arm in a.arms:
    label = arm.replace(":", "_").replace("/", "_").replace("\\", "_")
    if arm.startswith("col:"):
        label = "P"
    out = a.runs / (label + a.suffix)
    if out.exists():
        print(f"{out} exists, skipped", flush=True)
        continue
    out.mkdir()
    argv = list(argv0)
    argv[argv.index("-name") + 1] = str(out / "image")
    argv[-1] = str(ms)
    extra = shlex.split(a.extra)
    kind, *rest = arm.split(":", 1)[0], *arm.split(":")[1:]
    if kind in ("G", "unit"):
        nrows, nchan, na = shape(ms)
        phase = np.zeros((na, 2))
        if kind == "G":
            amp, seed = float(rest[0]), int(rest[1])
            phase = np.random.default_rng(seed).uniform(-amp / 2, amp / 2, (na, 2))
        side = cal_selfcal.write_row_gains(
            Ones(phase, nrows, nchan), out / "gains.bin", nrows
        )
        extra += ["-apply-diagonal-gains", str(side)]
    elif kind == "V":
        amp, rng = float(rest[0]), np.random.default_rng(int(rest[1]))
        dst = copy_of(ms)

        def change(v, amp=amp, rng=rng):
            u = rng.uniform(-0.5, 0.5, v.shape) + 1j * rng.uniform(-0.5, 0.5, v.shape)
            return v.astype(complex) * (1 + amp * u)

        rewrite(ms, dst, change)
        argv[-1] = str(dst)
    elif kind == "W":
        dst = copy_of(ms)
        rewrite(ms, dst, lambda v: v)
        argv[-1] = str(dst)
    elif kind == "col":
        argv[-1] = arm[4:]
    at = argv.index("-data-column") if "-data-column" in argv else len(argv) - 1
    argv[at:at] = [*extra, "-j", a.threads]
    (out / "argv.json").write_text(json.dumps(argv) + "\n")
    t0 = time.time()
    with open(out / "log.txt", "w") as log:
        rc = subprocess.run(
            [*([a.exe] if a.exe else [a.python, "-m", "rang.gemclean"]), *argv],
            env={
                **os.environ,
                "RANG_DIAG_LOOPS": str(out / "loops.txt"),
                "RANG_DIAG_PICKS": str(out / "picks.txt"),
            },
            stdout=log,
            stderr=subprocess.STDOUT,
            check=False,
        ).returncode
    (out / "gains.bin").unlink(missing_ok=True)
    print(f"{out.name}: rc {rc}, {time.time() - t0:.1f} s", flush=True)
