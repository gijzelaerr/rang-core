# SPDX-License-Identifier: MIT
"""v5_nash.py: the runs of research/v5-obit.md on nash (section 11, post hoc 2026-12-06).

The frozen driver ../v5_run.py runs on glacier (native GeMClean, Docker in WSL); its MFImage
input file (inp), its shared imaging arguments (common), its dataset settings (DS) and its
plans and contingency are imported from it unchanged. Only the execution layer is new: Linux,
GeMClean native, WSClean and MFImage under Apptainer, every imager under GNU time -v, every
job nice 19 and ionice -c3 under nash's heavy lock (shared slots).

    v5_nash.py simulate                 S1 with examples/gemclean_bench_simulate.py (untimed)
    v5_nash.py convert DS               MS -> Obit uvtab (ms_to_obit.py in the Obit image)
    v5_nash.py check-a DS               conversion check (a), check_uvtab.py
    v5_nash.py wm                       G7's WM-j16 pilot run again (WSClean minres, 1 channel), untimed
    v5_nash.py select                   select_sources.py against the re-made inputs, to select/
    v5_nash.py one ARM DS J REP [TAG]   one run (call under the heavy lock)
    v5_nash.py plan NAME                every run of plan NAME, each under its own lock ticket
    v5_nash.py inp DS J                 print the MFImage input file
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent
REPO = HERE.parents[3]
OUT = Path(os.environ.get("V5_OUT", Path.home() / "rang-data/outputs/20261206-v5-obit"))
BUILD = OUT / "build"
DATA = OUT / "data"
STAGE = Path.home() / "Build/tmp/20261206-v5-obit/stage"
GBIN = os.environ.get("V5_GBIN") or str(
    next(iter(sorted((BUILD / "bin").glob("gemclean-*"))), "")
)
OSIF = str(BUILD / "rang-obit_dc26694-p1.sif")
WSIF = str(BUILD / "rang-wsclean-native_3.7.sif")
VPY = str(REPO / ".venv/bin/python")
LOCK = ["python3", str(Path.home() / "Github/rang/tools/heavy_lock.py")]
LOCK_ENV = {"RANG_HEAVY_LOCK": "/home/gijs/rang-data/locks/heavy", "RANG_HEAVY_SLOTS": "44",
            "RANG_HEAVY_MEM_GB": "320"}  # fmt: skip
NICE = ["nice", "-n", "19", "ionice", "-c3"]
STATUS = Path(os.environ.get("V5_STATUS", OUT / "status.md"))
MS = {"S1": DATA / "s1.ms", "P": DATA / "cal.ms"}
# GB booked per run (shared slots = threads); the pilot's figures from G7 and section 8.
MEM = {
    ("S1", "G"): 8,
    ("S1", "W"): 8,
    ("S1", "O"): 8,
    ("P", "G"): 48,
    ("P", "W"): 48,
    ("P", "O"): 24,
}

# The frozen driver imports Windows helpers from G7's driver; give it stand-ins.
_g7 = types.ModuleType("g7_run")
for _n in ("now", "probe", "sha", "time_v", "win_stats", "wsl_path"):
    setattr(_g7, _n, lambda *a, **k: None)
sys.modules["g7_run"] = _g7
sys.path.insert(0, str(SCRIPTS))
import v5_run as frozen

frozen.HERE = (
    BUILD  # MFImage.TDF is read from the built image (build_images.sh), not the repo
)
frozen.UVDIR = OUT / "uv"
UVDIR = frozen.UVDIR


def now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def time_v(p: Path) -> dict:
    """GNU time -v: wall, user, system (s), peak RSS (GB)."""
    out = {}
    for ln in p.read_text().splitlines():
        k, _, v = ln.strip().rpartition(": ")
        if k.startswith("Elapsed (wall clock)"):
            parts = [float(x) for x in v.split(":")]
            out["wall_s"] = sum(x * 60**i for i, x in enumerate(reversed(parts)))
        elif k == "User time (seconds)":
            out["user_s"] = float(v)
        elif k == "System time (seconds)":
            out["sys_s"] = float(v)
        elif k == "Maximum resident set size (kbytes)":
            out["maxrss_gb"] = float(v) / 1024**2
        elif k == "Exit status":
            out["exit"] = int(v)
    if "wall_s" in out:
        out["cpu_per_wall"] = (out.get("user_s", 0) + out.get("sys_s", 0)) / max(
            out["wall_s"], 1e-9
        )
    return out


def load_probe() -> list[str]:
    """Shared host: the load is logged, not gated (the frozen spoil rule cannot hold on nash)."""
    lines = [f"time {now()}", "loadavg " + Path("/proc/loadavg").read_text().strip()]
    st = subprocess.run([*LOCK, "status"], capture_output=True, text=True, env={**os.environ, **LOCK_ENV},
                        check=False).stdout  # fmt: skip
    lines += ["lock:", *st.splitlines()]
    top = subprocess.run(
        ["top", "-b", "-n", "1", "-w", "200"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    lines += ["top:", *top.splitlines()[:25]]
    return lines


def sh(cmd: list[str], log: Path, cwd: Path | None = None) -> int:
    with open(log, "w") as f:
        f.write("$ " + " ".join(map(str, cmd)) + "\n")
        f.flush()
        return subprocess.call(
            [str(c) for c in cmd], stdout=f, stderr=subprocess.STDOUT, cwd=cwd
        )


def apptainer(
    sif: str,
    binds: list[tuple[Path | str, str, str]],
    args: list[str],
    env=None,
    pwd="/run",
):
    b = ",".join(f"{h}:{c}" + (":ro" if m == "ro" else "") for h, c, m in binds)
    e = []
    for k, v in (env or {}).items():
        e += ["--env", f"{k}={v}"]
    return [
        "apptainer",
        "exec",
        "--containall",
        "--cleanenv",
        *e,
        "--bind",
        b,
        "--pwd",
        pwd,
        sif,
        *args,
    ]


def status(line: str) -> None:
    old = STATUS.read_text().splitlines() if STATUS.exists() else []
    items = [ln for ln in old if ln.startswith("- ")]
    items = (items + [f"- {now()} {line}"])[-13:]
    STATUS.write_text("\n".join(["# V5 on nash"] + items) + "\n")


def simulate() -> int:
    d = DATA
    d.mkdir(parents=True, exist_ok=True)
    cmd = ["/usr/bin/time", "-v", "-o", d / "s1-simulate-time.txt", VPY, REPO / "examples/gemclean_bench_simulate.py",
           d / "s1.ms", "--sky", "S1", "--catalogue", d / "s1.json", "--noise-out", d / "noise.c64"]  # fmt: skip
    rc = sh(cmd, d / "s1-simulate.log")
    if rc == 0:
        (d / "noise.c64").unlink(missing_ok=True)
        f = d / "s1.ms" / "table.f0_TSM0"
        (d / "s1-sha256.txt").write_text(
            "".join(
                f"{sha(p)}  {p.name}\n" for p in sorted((d / "s1.ms").glob("table.f*"))
            )
        )
        print("S1 DATA file", sha(f)[:16], "(frozen e40c8801b5cf85c1)")
    return rc


def convert(ds: str) -> int:
    UVDIR.mkdir(parents=True, exist_ok=True)
    tmpl = "/src/Obit/ObitSystem/Obit/share/data/MKATTemplate.uvtab.gz"
    ms = MS[ds]
    cmd = apptainer(OSIF, [(ms.parent, "/data", "ro"), (UVDIR, "/uv", "rw"), (SCRIPTS, "/code", "ro")],
                    ["/usr/bin/time", "-v", "-o", f"/uv/{ds}-convert-time.txt", "python3", "/code/ms_to_obit.py",
                     f"/data/{ms.name}", "0", f"/uv/{ds}.uvtab", tmpl], pwd="/uv")  # fmt: skip
    t = time.perf_counter()
    with (
        open(UVDIR / f"{ds}.json", "w") as out,
        open(UVDIR / f"{ds}-convert.log", "w") as log,
    ):
        rc = subprocess.call(cmd, stdout=out, stderr=log)
    print(f"convert {ds} rc={rc} {time.perf_counter() - t:.0f}s")
    return rc


def check_a(ds: str) -> int:
    ms = MS[ds]
    cmd = apptainer(OSIF, [(ms.parent, "/data", "ro"), (UVDIR, "/uv", "ro"), (SCRIPTS, "/code", "ro")],
                    ["python3", "/code/check_uvtab.py", f"/data/{ms.name}", "0", f"{ds}.uvtab"], pwd="/uv")  # fmt: skip
    with open(OUT / "select" / f"check-a-{ds}.json", "w") as out:
        return subprocess.call(cmd, stdout=out)


def wm() -> int:
    """G7's WM arm at -j16 (research/results/g7-defaults-scripts/g7_run.py), for the pilot mask."""
    d = OUT / "select" / "WM-j16-r1"
    (d / "tmp").mkdir(parents=True, exist_ok=True)
    g7 = ["-size", "4096", "4096", "-scale", "3asec", "-weight", "briggs", "0.5", "-niter", "1000000",
          "-gain", "0.1", "-nmiter", "1000", "-abs-threshold", "0.003", "-data-column", "DATA", "-field", "0"]  # fmt: skip
    cmd = apptainer(WSIF, [(DATA, "/data", "ro"), (d, "/run", "rw")],
                    ["/usr/bin/time", "-v", "-o", "/run/time.txt", "wsclean", "-gridder", "wgridder", "-pol", "I",
                     "-no-update-model-required", "-temp-dir", "/run/tmp", *g7, "-mgain", "0.8", "-j", "16",
                     "-name", "/run/w", "/data/cal.ms"], env={"OMP_NUM_THREADS": "16"})  # fmt: skip
    rc = sh(cmd, d / "log.txt")
    shutil.rmtree(d / "tmp", ignore_errors=True)
    return rc


def select() -> None:
    import select_sources as s

    d = OUT / "select"
    s.S1_JSON = DATA / "s1.json"
    s.S1_IMG = Path(
        os.environ.get("V5_S1_GRID", OUT / "runs/W-S1-j16-r1/w-MFS-image.fits")
    )
    s.P_RUN = d / "WM-j16-r1"
    rec = {"S1": s.s1(d), "pilot-512": s.pilot(d)}
    (d / "v5-obit-sources-remade.json").write_text(json.dumps(rec, indent=1))
    frz = json.loads((SCRIPTS.parent / "v5-obit-sources.json").read_text())
    for k in rec:
        a, b = rec[k]["sources"], frz[k]["sources"]
        sep = [
            max(abs(x["ra_deg"] - y["ra_deg"]), abs(x["dec_deg"] - y["dec_deg"])) * 3600
            for x, y in zip(a, b)
        ]
        print(k, "sources", len(a), "frozen", len(b), "largest offset arcsec", max(sep) if sep else None,
              "mask px", rec[k]["noise_mask_pixels"], "frozen", frz[k]["noise_mask_pixels"])  # fmt: skip


def one(arm: str, ds: str, j: str, rep: str, tag: str = "") -> int:
    j_, rep_ = int(j), int(rep)
    name = f"{arm}-{ds}-j{j_}-r{rep_}" + (f"-{tag}" if tag else "")
    d = OUT / "runs" / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "load-before.txt").write_text("\n".join(load_probe()) + "\n")
    niter0 = tag.startswith("niter0")
    ms = MS[ds]
    if arm == "G":
        cmd = ["/usr/bin/time", "-v", "-o", d / "time.txt", GBIN, "-name", d / "g", *frozen.common(ds, j_),
               *(["-niter", "0"] if niter0 else []), "-no-update-model-required", ms]  # fmt: skip
    elif arm == "W":
        (d / "tmp").mkdir(exist_ok=True)
        par = ["-parallel-reordering", "1"] if j_ == 1 else []
        cmd = apptainer(WSIF, [(ms.parent, "/data", "ro"), (d, "/run", "rw")],
                        ["/usr/bin/time", "-v", "-o", "/run/time.txt", "wsclean", "-gridder", "wgridder", "-pol", "I",
                         "-no-update-model-required", "-temp-dir", "/run/tmp", *frozen.common(ds, j_),
                         *(["-niter", "0"] if niter0 else []), "-mgain", "0.8", *par, "-name", "/run/w",
                         f"/data/{ms.name}"], env={"OMP_NUM_THREADS": str(j_)})  # fmt: skip
    elif arm == "O":
        (d / "mfimage.inp").write_bytes(
            frozen.inp(ds, j_, niter=0 if niter0 else 1000000).encode()
        )
        cap = os.environ.get("V5_OBIT_CAP_S", "28800")  # 8 h (section 5)
        S = STAGE / name
        shutil.rmtree(S, ignore_errors=True)
        (S / "uv").mkdir(parents=True)
        (S / "run").mkdir()
        shutil.copy2(
            UVDIR / f"{ds}.uvtab", S / "uv"
        )  # MFImage opens its input read-write
        shutil.copy2(d / "mfimage.inp", S / "run")
        os.sync()
        cmd = apptainer(OSIF, [(S / "uv", "/uv", "rw"), (S / "run", "/run", "rw")],
                        ["timeout", cap, "/usr/bin/time", "-v", "-o", "/run/time.txt", "MFImage", "-input",
                         "/run/mfimage.inp", "-output", "/run/mfimage.out", "-pgmNumber", "1"])  # fmt: skip
    else:
        raise SystemExit(f"unknown arm {arm}")
    (d / "cmd.txt").write_text(" ".join(map(str, cmd)) + "\n")
    t = time.perf_counter()
    rc = sh(cmd, d / "log.txt")
    outer = time.perf_counter() - t
    if arm == "W":
        shutil.rmtree(d / "tmp", ignore_errors=True)
    if arm == "O":
        for f in (S / "run").iterdir():
            if f.is_file() and not f.name.endswith(".uvtab"):
                shutil.copy2(f, d)
        (d / "input-sha.txt").write_text(
            f"{sha(UVDIR / f'{ds}.uvtab')}  D-copy\n{sha(S / 'uv' / f'{ds}.uvtab')}  run-copy\n"
        )
        shutil.rmtree(S, ignore_errors=True)
    (d / "load-after.txt").write_text("\n".join(load_probe()) + "\n")
    stats = time_v(d / "time.txt") if (d / "time.txt").exists() else {}
    stats["outer_wall_s"] = outer
    hashes = {f.name: sha(f) for f in sorted(d.glob("*.fits"))}
    rec = {"run": name, "arm": arm, "ds": ds, "j": j_, "rep": rep_, "tag": tag, "rc": rc, "host": "nash",
           "end": now(), **stats, "sha256": hashes, "binary": GBIN if arm == "G" else (WSIF if arm == "W" else OSIF)}  # fmt: skip
    (d / "timing.json").write_text(json.dumps(rec, indent=1) + "\n")
    with open(OUT / "runs.tsv", "a") as f:
        f.write(
            f"{name}\t{rc}\t{stats.get('wall_s', float('nan')):.1f}\t{stats.get('maxrss_gb', float('nan')):.2f}\t{now()}\n"
        )
    if rep_ > 1:  # later repeats keep hashes only, as the frozen driver
        for f in d.glob("*.fits"):
            f.unlink()
    print(f"{name} rc={rc} wall={stats.get('wall_s', float('nan')):.1f}s")
    return rc


ORDER = ["G", "W", "O"]
PLANS = dict(frozen.PLANS)
# Post hoc (2026-12-06): on a shared host the -j16 S1 runs get a third repeat for the spread.
PLANS["s1"] = [
    (a, "S1", 16, r) for r in (1, 2, 3) for a in (ORDER if r % 2 else ORDER[::-1])
]


def plan(name: str) -> None:
    log = OUT / f"plan-{name}.log"
    with open(log, "a") as f:
        f.write(f"START {now()} pid {os.getpid()} plan {name}\n")
    status(f"plan {name} START")
    for arm, ds, j, rep in PLANS[name]:
        run = f"{arm}-{ds}-j{j}-r{rep}"
        if (OUT / "runs" / run / "timing.json").exists():
            continue
        if (
            arm == "O" and ds == "P" and (j == 1 or rep == 2)
        ):  # section 5 contingency, as frozen
            first = OUT / "runs" / "O-P-j16-r1" / "timing.json"
            r1 = json.loads(first.read_text()) if first.exists() else {}
            if (
                os.environ.get("V5_SKIP_OP1")
                or r1.get("rc", 0) != 0
                or r1.get("wall_s", 0) > 4 * 3600
            ):
                status(f"plan {name}: {run} skipped under the contingency of section 5")
                with open(log, "a") as f:
                    f.write(f"SKIP {run} (section 5 contingency) {now()}\n")
                continue
        t = time.time()
        cmd = [*LOCK, "run", "--slots", str(j), "--mem", str(MEM[(ds, arm)]), "--", *NICE, sys.executable,
               __file__, "one", arm, ds, str(j), str(rep)]  # fmt: skip
        rc = subprocess.call(cmd, env={**os.environ, **LOCK_ENV})
        with open(log, "a") as f:
            f.write(
                f"RUN {run} rc={rc} wall={time.time() - t:.0f}s (lock wait included) {now()}\n"
            )
        status(f"plan {name} {run} rc={rc} {time.time() - t:.0f}s incl. lock wait")
        if rc == 124 and arm == "O":
            continue
        if rc != 0:
            status(f"plan {name} STOPPED at {run} rc={rc}")
            sys.exit(rc)
    with open(log, "a") as f:
        f.write(f"END {now()}\n")
    status(f"plan {name} END")


def main() -> None:
    mode, args = sys.argv[1], sys.argv[2:]
    if mode == "simulate":
        sys.exit(simulate())
    elif mode == "convert":
        sys.exit(convert(args[0]))
    elif mode == "check-a":
        sys.exit(check_a(args[0]))
    elif mode == "wm":
        sys.exit(wm())
    elif mode == "select":
        select()
    elif mode == "one":
        sys.exit(one(*args[:5]))
    elif mode == "plan":
        for n in args:
            plan(n)
    elif mode == "inp":
        print(frozen.inp(args[0], int(args[1])))


if __name__ == "__main__":
    main()
