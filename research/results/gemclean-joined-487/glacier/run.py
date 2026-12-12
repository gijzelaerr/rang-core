# SPDX-License-Identifier: MIT
"""Issue #487 on glacier: gemclean main (d9c99fe2) against branch
gemclean-joined-487 on stop28's h5.ms (copied off D:), interleaved. #505's
run.py with the modes changed to two joined runs whose minor loop matters:
IQUV -join-polarizations over 4 joined channels (16 entries) and Stokes I
over 8 joined channels; -niter raised. The report's clean timings (minor,
resync, correction, major) are recorded beside wall time.

    python run.py ROOT REPS [--memory-report] [--modes iquv,ij8] [--niter N] [--threads J]
    [--arms main,branch]

ROOT holds bin/gemclean-{main,branch}.exe and h5.ms; outputs go in
ROOT/img (or ROOT/memrep). Run inside one exclusive heavy_lock hold. Peak RSS
is the process's PeakWorkingSetSize, read from its handle after exit (and
PeakPagefileUsage, its peak commit); there is no /usr/bin/time on Windows.
"""

import ctypes
import hashlib
import json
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
    "NITER",
    "-mgain",
    "0.9",
    "-auto-threshold",
    "3",
    "-data-column",
    "DATA",
    "-no-update-model-required",
    "-j",
    "THREADS",
]
NITER = "20000"
THREADS = "8"
MODES = {
    "iquv": [
        *("-channels-out", "4", "-join-channels"),
        *("-pol", "IQUV", "-join-polarizations", "-no-reorder"),
    ],
    "ij8": [*("-channels-out", "8", "-join-channels"), "-pol", "I", "-no-reorder"],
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


def run(root: Path, out: Path, arm: str, mode: str, extra: list[str]) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    (out / "tmp").mkdir(exist_ok=True)
    exe = root / "bin" / f"gemclean-{arm}.exe"
    cmd = [
        str(exe),
        "-name",
        str(out / "img"),
        *[{"NITER": NITER, "THREADS": THREADS}.get(a, a) for a in COMMON],
        *MODES[mode],
        *extra,
        "-temp-dir",
        str(out / "tmp"),
        str(root / "h5.ms"),
    ]
    t0 = time.time()
    started = time.strftime("%Y-%m-%dT%H:%M:%S")
    with open(out / "gemclean.log", "w") as f:
        p = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT)
        p.wait()
        ws, commit = peaks(p._handle)
    wall = time.time() - t0
    fits = sorted(out.glob("img*.fits"))
    hashes = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in fits}
    (out / "fits.sha256").write_text("".join(f"{h}  {n}\n" for n, h in hashes.items()))
    rec = {
        "arm": arm,
        "mode": mode,
        "rc": p.returncode,
        "started": started,
        "wall_s": round(wall, 2),
        "peak_ws_kB": ws // 1024,
        "peak_commit_kB": commit // 1024,
        "fits": hashes,
    }
    try:
        rep = json.loads((out / "img-report.json").read_text())
        rec["seconds"] = rep.get("seconds")
        run = rep.get("run") or (rep.get("runs") or [None])[0]
        if isinstance(run, dict):
            rec["clean_s"] = run.get("seconds")
            rec["components"] = run.get("components")
            rec["work"] = run.get("work")
            rec["resyncs"] = run.get("resyncs")
        rec["stage_s"] = rep.get("seconds")
        mem = rep.get("memory")
        if mem:
            ps = mem["phases"]
            rec["phases"] = {p["label"]: int(p["heap_peak_bytes"]) for p in ps}
    except (OSError, ValueError, KeyError):
        pass
    return rec


def main():
    root, reps = Path(sys.argv[1]), int(sys.argv[2])
    memrep = "--memory-report" in sys.argv
    sub = "memrep" if memrep else "img"
    if "--sub" in sys.argv:
        sub = sys.argv[sys.argv.index("--sub") + 1]
    extra = ["-memory-report"] if memrep else []
    log = root / f"{sub}.jsonl"
    global NITER, THREADS
    for flag in ("--niter", "--threads"):
        if flag in sys.argv:
            v = sys.argv[sys.argv.index(flag) + 1]
            if flag == "--niter":
                NITER = v
            else:
                THREADS = v
    modes = list(MODES)
    if "--modes" in sys.argv:
        modes = sys.argv[sys.argv.index("--modes") + 1].split(",")
    arms = list(ARMS)
    if "--arms" in sys.argv:
        arms = sys.argv[sys.argv.index("--arms") + 1].split(",")
    for rep in range(1, reps + 1):
        for arm in arms:
            for mode in modes:
                rec = run(root, root / sub / f"{mode}-{arm}-{rep}", arm, mode, extra)
                rec["rep"] = rep
                with open(log, "a") as f:
                    f.write(json.dumps(rec) + "\n")
                print(
                    arm,
                    mode,
                    rep,
                    rec["rc"],
                    rec["wall_s"],
                    rec["peak_ws_kB"],
                    flush=True,
                )


if __name__ == "__main__":
    main()
