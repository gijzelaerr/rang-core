# SPDX-License-Identifier: MIT
"""Issue #480 on glacier: `Convolver::inverse_scaled` before and after
(kept rows, column blocks), interleaved.

    python run.py ROOT gemclean REPS [THREADS]
    python run.py ROOT p10 REPS N CHANNELS [THREADS]

ROOT holds bin/{gemclean,p10_bench}-{main,branch}.exe and h5.ms (stop28's,
copied off D:). `main` is the branch's first commit: origin/main's library
with the per-call timer in p10_bench. `gemclean` images h5.ms at 2048² in
Stokes I (multiscale) and IQUV (two joined channels, joined polarisations);
gemclean does not call `inverse_scaled`, so this arm is a control. `p10`
runs `p10_bench N CHANNELS 3`, whose find_maxima form (b) is the function's
only caller. Run inside one heavy_lock hold. Peak RSS is the process's
PeakWorkingSetSize, read from its handle after exit (and PeakPagefileUsage,
its peak commit); #506's run.py with the modes changed. FIRST_REP numbers a
later batch's repetitions on from an earlier one's.
"""

import ctypes
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from ctypes import wintypes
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
    "2000",
    "-mgain",
    "0.9",
    "-auto-threshold",
    "3",
    "-data-column",
    "DATA",
    "-no-update-model-required",
]
MODES = {
    "i": ["-pol", "I", "-multiscale"],
    "iquv": [
        "-channels-out",
        "2",
        "-join-channels",
        "-pol",
        "IQUV",
        "-join-polarizations",
        "-no-reorder",
    ],
}


class PMC(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def peaks(handle) -> tuple[int, int]:
    c = PMC()
    c.cb = ctypes.sizeof(PMC)
    psapi = ctypes.WinDLL("psapi")
    psapi.GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(PMC),
        wintypes.DWORD,
    ]
    if not psapi.GetProcessMemoryInfo(int(handle), ctypes.byref(c), c.cb):
        return (0, 0)
    return c.PeakWorkingSetSize, c.PeakPagefileUsage


def timed(cmd: list[str], log: Path, env=None) -> dict:
    t0 = time.time()
    with open(log, "w") as f:
        p = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, env=env)
        p.wait()
        ws, commit = peaks(p._handle)
    return {
        "rc": p.returncode,
        "wall_s": round(time.time() - t0, 2),
        "peak_ws_kB": ws // 1024,
        "peak_commit_kB": commit // 1024,
    }


def gemclean(root: Path, out: Path, arm: str, mode: str, threads: str) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    (out / "tmp").mkdir(exist_ok=True)
    cmd = [
        str(root / "bin" / f"gemclean-{arm}.exe"),
        "-name",
        str(out / "img"),
        *COMMON,
        "-j",
        threads,
        *MODES[mode],
        "-temp-dir",
        str(out / "tmp"),
        str(root / "h5.ms"),
    ]
    rec = {"arm": arm, "mode": mode, **timed(cmd, out / "gemclean.log")}
    fits = sorted(out.glob("img*.fits"))
    rec["fits"] = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in fits}
    return rec


def p10(root: Path, out: Path, arm: str, n: str, channels: str, threads: str) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, RAYON_NUM_THREADS=threads)
    cmd = [str(root / "bin" / f"p10_bench-{arm}.exe"), n, channels, "3"]
    rec = {"arm": arm, "n": int(n), **timed(cmd, out / "p10.log", env)}
    text = (out / "p10.log").read_text()
    for key, label in (
        ("inverse_scaled", "inverse_scaled, one scale"),
        ("form_b", r"find_maxima \(b\), 3 scales"),
        ("form_a", r"find_maxima \(a\), 3 scales"),
    ):
        m = re.search(label + r": mean ([\d.]+) s, min ([\d.]+) s", text)
        if m:
            rec[key + "_mean_s"], rec[key + "_min_s"] = float(m[1]), float(m[2])
    m = re.search(r"inverse_scaled output bits (\w+)", text)
    rec["bits"] = m[1] if m else None
    return rec


def main():
    root, what, reps = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3])
    rest = sys.argv[4:]
    log = root / f"{what}.jsonl"
    first = int(os.environ.get("FIRST_REP", "1"))
    for rep in range(first, first + reps):
        # Interleaved, and the first arm alternates.
        arms = ARMS if rep % 2 else ARMS[::-1]
        if what == "gemclean":
            threads = rest[0] if rest else "4"
            for mode in MODES:
                for arm in arms:
                    out = root / "img" / f"{arm}-{mode}-{rep}"
                    rec = {"rep": rep, **gemclean(root, out, arm, mode, threads)}
                    with open(log, "a") as f:
                        f.write(json.dumps(rec) + "\n")
                    print(
                        rec["arm"],
                        mode,
                        rep,
                        rec["rc"],
                        rec["wall_s"],
                        rec["peak_ws_kB"],
                    )
        else:
            n, channels = rest[0], rest[1]
            threads = rest[2] if len(rest) > 2 else "4"
            for arm in arms:
                out = root / "p10" / f"{arm}-{n}-{rep}"
                rec = {
                    "rep": rep,
                    "threads": int(threads),
                    **p10(root, out, arm, n, channels, threads),
                }
                with open(log, "a") as f:
                    f.write(json.dumps(rec) + "\n")
                print(rec)


if __name__ == "__main__":
    main()
