# SPDX-License-Identifier: MIT
"""Issue #481, the Rust half, on glacier: gemclean main (6eebfe6c) against
branch gemclean-model-481 on a copy of stop28's h5.ms, interleaved, with the
model column written (gemclean-joined-487's run.py with the model write on).

    python run.py ROOT prepare
    python run.py ROOT time REPS [--sub NAME] [--threads J]
    python run.py ROOT other

ROOT holds bin/gemclean-{main,branch}.exe and pristine/h5.ms (no MODEL_DATA).
`prepare` copies it to ROOT/prepared/h5.ms and images it once with main's
binary, which adds MODEL_DATA and leaves the model image ROOT/prep/img-model.fits.
`time` runs, per repetition and arm, two modes on a fresh copy of the
prepared MS (ROOT/work/h5.ms, so every run starts from the same bytes and the
column exists):

  image    the imaging run, the model column updated after it (the default)
  predict  -predict of the preparation run's model image: the write alone

and records wall time, the binary's own model-write seconds (its stderr
line), peak working set and a SHA-256 of every file of the MS afterwards.
Run `time` inside one exclusive heavy_lock hold.

`other` is the identity check on new values: the timed runs write the model
the preparation run had already put in the column, so their MS hashes cannot
show a cell left unwritten. It makes a second model (2,000 components, the MS
not written) as ROOT/other/img-model.fits and predicts it with each binary
into a fresh copy of the prepared MS (ROOT/other.jsonl).
"""

import ctypes
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

ARMS = ("main", "branch")
MODES = ("image", "predict")
IMAGE = [
    *("-size", "2048", "2048", "-scale", "1.5asec", "-weight", "briggs", "0.5"),
    *("-niter", "20000", "-mgain", "0.9", "-auto-threshold", "3"),
    *("-data-column", "DATA", "-pol", "I"),
]
THREADS = "8"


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


def peak_ws(handle) -> int:
    c = PMC()
    c.cb = ctypes.sizeof(PMC)
    psapi = ctypes.WinDLL("psapi")
    psapi.GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(PMC),
        wintypes.DWORD,
    ]
    if not psapi.GetProcessMemoryInfo(int(handle), ctypes.byref(c), c.cb):
        return 0
    return c.PeakWorkingSetSize


def ms_hashes(ms: Path) -> dict:
    return {
        p.relative_to(ms).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(ms.rglob("*"))
        if p.is_file()
    }


def gemclean(root: Path, arm: str, mode: str, ms: Path, out: Path, extra=()) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    (out / "tmp").mkdir(exist_ok=True)
    exe = root / "bin" / f"gemclean-{arm}.exe"
    if mode == "image":
        name = out / "img"
        options = [*IMAGE, "-temp-dir", str(out / "tmp"), *extra]
    else:
        prefix = "other" if mode == "predict-other" else "prep"
        name, options = root / prefix / "img", ["-predict", "-pol", "I"]
    cmd = [str(exe), "-name", str(name), *options, "-j", THREADS, str(ms)]
    log = out / "gemclean.log"
    t0 = time.time()
    started = time.strftime("%Y-%m-%dT%H:%M:%S")
    with open(log, "w") as f:
        p = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT)
        p.wait()
        ws = peak_ws(p._handle)
    wall = time.time() - t0
    text = log.read_text(errors="replace")
    m = re.search(r"rows predicted into .* blocks, ([0-9.]+) s\)", text)
    fits = sorted(out.glob("img*.fits"))
    return {
        "arm": arm,
        "mode": mode,
        "rc": p.returncode,
        "started": started,
        "wall_s": round(wall, 2),
        "model_write_s": float(m.group(1)) if m else None,
        "model_line": m.group(0) if m else None,
        "peak_ws_kB": ws // 1024,
        "fits": {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in fits},
    }


def fresh(root: Path) -> Path:
    """ROOT/work/h5.ms as a new copy of the prepared MS."""
    work = root / "work" / "h5.ms"
    if work.exists():
        shutil.rmtree(work)
    shutil.copytree(root / "prepared" / "h5.ms", work)
    return work


def main():
    root, what = Path(sys.argv[1]).resolve(), sys.argv[2]
    global THREADS
    if "--threads" in sys.argv:
        THREADS = sys.argv[sys.argv.index("--threads") + 1]
    if what == "prepare":
        ms = root / "prepared" / "h5.ms"
        shutil.copytree(root / "pristine" / "h5.ms", ms)
        rec = gemclean(root, "main", "image", ms, root / "prep")
        rec["ms"] = ms_hashes(ms)
        (root / "prepare.json").write_text(json.dumps(rec, indent=1))
        print(rec["rc"], rec["wall_s"], rec["model_line"], flush=True)
        return
    if what == "other":
        made = gemclean(
            root, "main", "image", fresh(root), root / "other",
            ["-niter", "2000", "-no-update-model-required"],
        )  # fmt: skip
        prepared = json.loads((root / "prepare.json").read_text())["ms"]
        for arm in ARMS:
            ms = fresh(root)
            rec = gemclean(root, arm, "predict-other", ms, root / "other" / arm)
            files = ms_hashes(ms)
            rec["model_fits"] = made["fits"]["img-model.fits"]
            rec["ms"] = files
            rec["changed"] = sorted(k for k in files if files[k] != prepared.get(k))
            with open(root / "other.jsonl", "a") as f:
                f.write(json.dumps(rec) + "\n")
            print(arm, rec["rc"], rec["wall_s"], rec["changed"], flush=True)
        return
    reps = int(sys.argv[3])
    sub = "time"
    if "--sub" in sys.argv:
        sub = sys.argv[sys.argv.index("--sub") + 1]
    for rep in range(1, reps + 1):
        for arm in ARMS:
            for mode in MODES:
                ms = fresh(root)
                rec = gemclean(root, arm, mode, ms, root / sub / f"{mode}-{arm}-{rep}")
                files = ms_hashes(ms)
                h = hashlib.sha256()
                for name, digest in files.items():
                    h.update(f"{digest}  {name}\n".encode())
                rec.update(rep=rep, ms_files=len(files), ms_sha256=h.hexdigest())
                rec["table_lock"] = files["table.lock"]
                rec["model_tsm"] = {
                    k: v for k, v in files.items() if k.count("/") == 0 and "_TSM" in k
                }
                with open(root / f"{sub}.jsonl", "a") as f:
                    f.write(json.dumps(rec) + "\n")
                print(arm, mode, rep, rec["rc"], rec["wall_s"], rec["model_write_s"],
                      rec["ms_sha256"][:12], flush=True)  # fmt: skip


if __name__ == "__main__":
    main()
