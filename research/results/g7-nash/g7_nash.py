# SPDX-License-Identifier: MIT
"""g7-nash: G7's imager comparison (research/g7-defaults.md) redone on nash, research/g7-nash.md.

    python3 g7_nash.py smoke ARM            # 512 x 512 cut of the arm's command line, not timed
    python3 g7_nash.py run ARM J REP        # one timed run; call it inside an exclusive hold

Arms (G7's pairing at matched gridder accuracy, section 3 of g7-defaults.md):
  GD  gemclean (snelkat 0.7.0)  -double -wgridder-accuracy 1e-6
  GC  gemclean (snelkat 0.7.0)  -single -wgridder-accuracy 1e-4   (0.7.0's default)
  WN  WSClean 3.7 native nash   -no-min-grid-resolution -wgridder-accuracy 1e-6
  WM  WSClean 3.7 native nash   its own default grid and accuracy (1e-4)

A run: a real copy of the input into the run directory and `sync` (under the run's mask), the
copy and the arm's program files read in full (page cache, as #430 amendment 14.6), then the
command under measure.py (wall, CPU, peak RSS, neighbour load) and GNU time -v, pinned with
numactl to cores of node 1 with node 1's memory. Afterwards the copy is deleted; round 1 at
-j 16 keeps the FITS files the scorer needs, other runs keep the model's SHA-256 only.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
R = Path("/home/gijs/rang-data/outputs/20261222-g7-nash")
MS = R / "inputs/cal.ms"
V = R / "venv-070"
SIF = (
    "/home/gijs/rang-data/oracles/wsclean-native-nash/rang-wsclean-native-nash_3.7.sif"
)
NODE1 = ",".join(map(str, range(5, 36, 2)))  # 16 cores of node 1, as #430 amendment 14
MASK = {
    16: ["numactl", f"--physcpubind={NODE1}", "--membind=1"],
    1: ["numactl", "--physcpubind=35", "--membind=1"],
}
MAX_NEIGHBOUR = 4.0  # cores, mean over the run (#430 amendment 14.6)
QUOTA = 9500  # G

COMMON = [
    "-size", "4096", "4096", "-scale", "3asec", "-weight", "briggs", "0.5",
    "-niter", "1000000", "-gain", "0.1", "-nmiter", "1000", "-abs-threshold", "0.003",
    "-data-column", "DATA", "-field", "0",
]  # fmt: skip
GEM = {
    "GD": ["-double", "-wgridder-accuracy", "1e-6"],
    "GC": ["-single", "-wgridder-accuracy", "1e-4"],
}
WSC = {
    "WN": ["-no-min-grid-resolution", "-wgridder-accuracy", "1e-6"],
    "WM": [],
}


def log(*a):
    print(time.strftime("%Y-%m-%dT%H:%M:%S%z"), *a, flush=True)


def sh(cmd, **k):
    return subprocess.run([str(c) for c in cmd], check=True, **k)


def out(cmd):
    return subprocess.run([str(c) for c in cmd], capture_output=True, text=True,
                          check=False).stdout  # fmt: skip


def quota_g():
    for line in out(["quota", "-w"]).splitlines():
        if line.startswith("/"):
            return int(line.split()[1].rstrip("*")) // 1048576
    sys.exit("no quota line")


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 24), b""):
            h.update(b)
    return h.hexdigest()


def command(arm, j, d, ms, size=None):
    common = list(COMMON)
    if size:  # smoke: a small cut of the same command line
        common[1:3] = [str(size), str(size)]
        common[common.index("-niter") + 1] = "100"
    if arm in GEM:
        return [V / "bin/gemclean", "-name", d / "g", *common, "-j", str(j), *GEM[arm],
                "-no-update-model-required", ms], {}  # fmt: skip
    par = ["-parallel-reordering", "1"] if j == 1 else []
    return ["apptainer", "exec", "--cleanenv", "--env", f"OMP_NUM_THREADS={j}",
            "--bind", f"{d}:{d}", SIF,
            "wsclean", "-gridder", "wgridder", *WSC[arm], "-pol", "I",
            "-no-update-model-required", "-temp-dir", d / "tmp", *common, "-mgain", "0.8",
            "-j", str(j), *par, "-name", d / "w", ms], {}  # fmt: skip


def env_for(j):
    e = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("RANG_ARCHIVE", "RANG_FIXTURE"))
    }
    e.update(
        OMP_NUM_THREADS=str(j), RAYON_NUM_THREADS=str(j), OPENBLAS_NUM_THREADS=str(j)
    )
    return e


def hms(t):
    h, m, sec = t.split(":")
    return round(int(h) * 3600 + int(m) * 60 + float(sec), 2)


def phases(arm, d, logtext):
    """Phases as each tool already reports them; nothing is added to the timed run.
    GeMClean: its -report.json (read, weights, PSF, initial dirty, major, minor, resync; the
    gridding and FFT inside a major cycle are not reported apart). WSClean: its log's
    `Inversion: ..., prediction: ..., deconvolution: ...` line and major-iteration count."""
    if arm in GEM:
        rep = json.loads((d / "g-report.json").read_text())
        s, rs = rep["seconds"], rep["run"]["seconds"]
        return {
            "read": s["read"], "weights": s["weights"], "psf": s["psf_2n"],
            "initial_dirty": rs["initial_dirty"], "major": rs["major"],
            "minor": rs["minor"], "resync": rs["resync"], "clean": s["clean"],
            "restore_write": s["restore"] + s["write"], "wall": s["wall"],
            "major_cycles": rep["run"]["major_cycles"], "components": rep["run"]["components"],
            "gridder_single": rep["gridder_single"], "wgridder_accuracy": rep["wgridder_accuracy"],
            "peak_memory_bytes": rep.get("peak_memory_bytes"),
        }  # fmt: skip
    out = {}
    m = re.findall(r"Inversion: ([0-9:.]+), prediction: ([0-9:.]+), deconvolution: ([0-9:.]+)",
                   logtext)  # fmt: skip
    if m:
        out.update(zip(("inversion", "prediction", "deconvolution"), map(hms, m[-1])))
    c = re.findall(r"(\d+) major iterations were performed", logtext)
    out["major_cycles"] = int(c[-1]) if c else None
    out["loaded_in_memory"] = "Loading data in memory" in logtext
    return out


def accuracy_ok(arm, ph):
    """Section 4.1: GeMClean's report shows the pair's precision and accuracy. WSClean's log does
    not print them; its record is the command line in cmd.txt."""
    if arm == "GD":
        return ph["gridder_single"] is False and ph["wgridder_accuracy"] == 1e-6
    if arm == "GC":
        return ph["gridder_single"] is True and ph["wgridder_accuracy"] == 1e-4
    return True


def run(arm, j, rep):
    j, rep = int(j), int(rep)
    name = f"{arm}-j{j}-r{rep}"
    keep = j == 16 and rep == 1
    for attempt in range(
        3
    ):  # an invalid (loaded) run is kept and repeated, at most twice
        d = R / "runs" / (name if attempt == 0 else f"{name}-again{attempt}")
        if (d / "result.json").exists():
            r = json.loads((d / "result.json").read_text())
            if r["valid"]:
                log("done already", d.name)
                return
            continue
        q = quota_g()
        if q + 30 > QUOTA:
            sys.exit(f"quota {q} G + 30 G over {QUOTA} G")
        if d.exists():
            shutil.rmtree(d)
        (d / "tmp").mkdir(parents=True)
        ms = d / "run.ms"
        sh([*MASK[j], "cp", "-a", MS, ms])
        sh(["chmod", "-R", "u+w", ms])
        if ms.is_symlink() or not ms.is_dir():
            sys.exit(f"{ms} is not a real copy")
        sh(["sync", "-f", ms])
        prog = [V] if arm in GEM else [SIF]
        sh([*MASK[j], "bash", "-c", 'find "$@" -type f -print0 | xargs -0 cat > /dev/null',
            "_", ms, *prog])  # fmt: skip
        cmd, _ = command(arm, j, d, ms)
        (d / "cmd.txt").write_text(" ".join(map(str, cmd)) + "\n")
        prov = {
            "name": d.name, "arm": arm, "j": j, "rep": rep, "binding": MASK[j],
            "cmd": [str(c) for c in cmd], "uptime": out(["uptime"]).strip(),
            "numastat_before": out(["numastat"]), "quota_g": q,
            "governor": Path("/sys/devices/system/cpu/cpu35/cpufreq/scaling_governor")
            .read_text().strip(),
            "lock_status": out(["python3", "/home/gijs/Github/rang/tools/heavy_lock.py",
                                "status"]),
        }  # fmt: skip
        log("start", d.name)
        mj = d / "measure.json"
        with open(d / "log.txt", "w") as lf:
            rc = subprocess.run(
                [*MASK[j], "python3", HERE / "measure.py", mj, "--",
                 "/usr/bin/time", "-v", "-o", d / "time.txt", *cmd],
                env=env_for(j), stdout=lf, stderr=subprocess.STDOUT, check=False,
            ).returncode  # fmt: skip
        prov.update(numastat_after=out(["numastat"]), rc=rc)
        (d / "provenance.json").write_text(json.dumps(prov, indent=1) + "\n")
        m = json.loads(mj.read_text())
        stem = d / ("g" if arm in GEM else "w")
        files = {}
        for kind in ("model", "image", "residual", "dirty", "psf"):
            f = Path(f"{stem}-{kind}.fits")
            if f.exists():
                files[kind] = sha(f)
        t = (d / "time.txt").read_text()
        tv = {
            k: re.search(p, t).group(1)
            for k, p in (("user_s", r"User time \(seconds\): ([0-9.]+)"),
                         ("sys_s", r"System time \(seconds\): ([0-9.]+)"),
                         ("maxrss_kb", r"Maximum resident set size \(kbytes\): (\d+)"))
            if re.search(p, t)
        }  # fmt: skip
        r = {
            "name": d.name, "arm": arm, "j": j, "rep": rep, "rc": rc,
            "wall_s": m["wall_s"], "cpu_s": m["cpu_s"], "peak_rss_gb": m["peak_rss_gb"],
            "neighbour_mean": m["neighbour_cores_mean"], "neighbour_p95": m["neighbour_cores_p95"],
            "time_v": tv, "started": m["started"], "sha256": files,
            "phases": {},
        }  # fmt: skip
        try:
            r["phases"] = phases(arm, d, (d / "log.txt").read_text(errors="replace"))
        except (OSError, KeyError, ValueError) as e:
            r["phases"] = {"error": repr(e)}
        r["accuracy_ok"] = (
            rc == 0 and "error" not in r["phases"] and accuracy_ok(arm, r["phases"])
        )
        r["valid"] = r["accuracy_ok"] and m["neighbour_cores_mean"] <= MAX_NEIGHBOUR
        (d / "result.json").write_text(json.dumps(r, indent=1) + "\n")
        log(
            "end",
            json.dumps(
                {
                    k: r[k]
                    for k in (
                        "name",
                        "rc",
                        "wall_s",
                        "cpu_s",
                        "peak_rss_gb",
                        "neighbour_mean",
                        "valid",
                    )
                }
            ),
        )
        shutil.rmtree(ms)
        shutil.rmtree(d / "tmp", ignore_errors=True)
        if not keep:  # round 1 at -j 16 keeps its FITS files for the scorer
            for f in d.glob("*.fits"):
                f.unlink()
        if rc:
            sys.exit(f"{d.name} rc={rc}")
        if not r["accuracy_ok"]:
            sys.exit(f"{d.name}: precision or accuracy not as frozen (section 4.1)")
        if r["valid"]:
            return
        log("NEIGHBOUR-LOAD", d.name, r["neighbour_mean"], "repeating")
    sys.exit(f"{name}: no valid run in three attempts")


def smoke(arm):
    d = R / "smoke" / arm
    if d.exists():
        shutil.rmtree(d)
    (d / "tmp").mkdir(parents=True)
    cmd, _ = command(arm, 4, d, MS, size=512)
    (d / "cmd.txt").write_text(" ".join(map(str, cmd)) + "\n")
    t = time.monotonic()
    with open(d / "log.txt", "w") as lf:
        rc = subprocess.run([*MASK[16][:1], "--physcpubind=29,31,33,35", "--membind=1", *cmd],
                            env=env_for(4), stdout=lf, stderr=subprocess.STDOUT,
                            check=False).returncode  # fmt: skip
    log("smoke", arm, "rc", rc, f"{time.monotonic() - t:.1f} s")
    print((d / "log.txt").read_text(errors="replace")[-3000:])
    return rc


if __name__ == "__main__":
    if sys.argv[1] == "smoke":
        sys.exit(smoke(sys.argv[2]))
    if sys.argv[1] == "run":
        sys.exit(run(*sys.argv[2:5]))
    sys.exit(__doc__)
