# SPDX-License-Identifier: MIT
"""P11's stage 0 re-test, research/p11-parallel-deconv.md section 9 (amendment of 2026-12-03).
The cuts and the crops are stage0.py's, the gemclean command lines are stage0.sh's.

    retest.py cycle3 ROOT         make the cycle-3 dump (inside a shared hold)
    retest.py pair ROOT ARM N     one pair, inside an exclusive hold (N = 0: the warm-up)
    retest.py queue ROOT ARM...   for each ARM pairs 0-3: one exclusive hold per pair
    retest.py collect ROOT OUT    S0, spread and validity of every arm
"""

import hashlib
import json
import os
import re
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import psutil

HERE = Path(__file__).resolve().parent
MAIN = Path("C:/Users/gijsm/Github/rang")
LOCK = MAIN / "tools/heavy_lock.py"
GPU = Path("C:/Users/gijsm/.gpu/gpu_run.py")
SCALES = (HERE / "scales.txt").read_text().strip()
GIB = 2**30
# arm: dump directory, maxsize, box side, threads per box (0: 16 // active boxes, active only)
ARMS = {
    "par2048": ("dump/replay", 2048, 2560, 4),
    "par1024": ("dump/replay", 1024, 1536, 1),
    "active1024": ("dump/replay", 1024, 1536, 0),
    "cyc3-2048": ("dump3", 2048, 2560, 4),
    "cyc3-1024": ("dump3", 1024, 1536, 1),
}
JOINED = ["-join-channels", "-fit-spectral-pol", "2", "-multiscale"]


def serial_argv(root, dump, out, nmiter=1):
    return [
        str(root / "gemclean.exe"), "-name", str(out / "run"),
        "-size", "4096", "4096", "-scale", "1asec", "-channels-out", "4",
        "-niter", "1000000", "-nmiter", str(nmiter), "-mgain", "0.9",
        "-auto-threshold", "3", *JOINED, "-multiscale-cache-gb", "30",
        "-multiscale-scales", SCALES, "-j", "16", "-replay", str(root / dump),
    ]  # fmt: skip


def box_argv(root, box, out, side, level, threads, cache):
    return [
        str(root / "gemclean.exe"), "-name", str(out / "run"),
        "-size", str(side), str(side), "-scale", "1asec", "-channels-out", "4",
        "-niter", "1000000", "-nmiter", "1", "-mgain", "0.9", "-threshold", level,
        *JOINED, "-multiscale-cache-gb", str(cache), "-multiscale-scales", SCALES,
        "-fits-mask", str(box / "mask.fits"), "-j", str(threads), "-replay", str(box),
    ]  # fmt: skip


def paged():
    """GiB read in and written out by the host since boot (P10's timing_arm.py)."""
    q = (
        "$m = Get-CimInstance Win32_PerfRawData_PerfOS_Memory; "
        "'{0} {1}' -f $m.PagesInputPersec, $m.PagesOutputPersec"
    )
    done = subprocess.run(
        ["powershell", "-NoProfile", "-Command", q],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    return [int(v) * 4096 / GIB for v in done.stdout.split()]


def timed(jobs, inputs):
    """Run every (argv, out) at once; sample memory every 0.5 s; judge 9.5's validity."""
    size = sum(f.stat().st_size for d in inputs for f in d.glob("*.fits")) / GIB
    low, stop, procs = [psutil.virtual_memory().available / GIB], threading.Event(), []
    killed = []

    def watch():
        while not stop.wait(0.5):
            have = psutil.virtual_memory().available / GIB
            low[0] = min(low[0], have)
            if have < 3 and not killed:  # ends only this script's own children
                killed.append(True)
                for p in procs:
                    p.kill()

    load = psutil.cpu_percent(interval=2)
    before = paged()
    thread = threading.Thread(target=watch)
    thread.start()
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    t = time.perf_counter()
    logs = []
    for argv, out in jobs:
        out.mkdir(parents=True)
        logs.append(open(out / "out.txt", "w"))  # noqa: SIM115
        procs.append(subprocess.Popen(argv, stdout=logs[-1], stderr=subprocess.STDOUT))
    codes = [p.wait() for p in procs]
    wall = time.perf_counter() - t
    stop.set()
    thread.join()
    for log in logs:
        log.close()
    after = paged()
    read, written = after[0] - before[0], after[1] - before[1]
    why = []
    if any(codes):
        why.append(f"exit codes {codes}")
    if low[0] < 2 or killed:
        why.append(f"available {low[0]:.2f} GiB")
    if written > 1:
        why.append(f"written out {written:.2f} GiB")
    if read > 5 + size:
        why.append(f"read in {read:.2f} GiB, bound {5 + size:.2f}")
    return {
        "started": started,
        "wall": wall,
        "cpu_percent_before": load,
        "available_min_gib": round(low[0], 2),
        "paged_in_gib": round(read, 2),
        "paged_out_gib": round(written, 2),
        "inputs_gib": round(size, 2),
        "invalid": why,
    }


def replay(out):
    """The timings and the checks of one replay; its FITS are hashed and deleted."""
    r = json.loads((out / "run-replay.json").read_text())
    log = (out / "out.txt").read_text()
    fits = sorted(out.glob("run-*.fits"))
    digest = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in fits}
    for f in fits:
        f.unlink()
    ms = r["multiscale"]
    return {
        "minor_resync": r["timings"]["minor"] + r["timings"]["resync"],
        "timings": r["timings"],
        "components": int(r["components"]),
        "sub_minor_loops": int(ms["sub_minor_loops"]),
        "fourier_resync": bool(ms.get("fourier_resync")),
        "falls_back": "does not apply" in log,
        "model_sum": r["model_sum"],
        "fits_sha256": digest,
        "log": [x for x in log.splitlines() if x.startswith("gemclean cycle")],
    }


def level_of(log):
    """Section 4's L = max(threshold, (1 - mgain) peak) from the run's own log line."""
    peak, threshold = re.search(r"peak (\S+), threshold ([^,\s]+)", log[0]).groups()
    return f"{max(float(threshold), 0.1 * float(peak)):.5e}"


def run_serial(root, dump, out):
    host = timed([(serial_argv(root, dump, out), out)], [root / dump])
    return {"host": host} | ({} if host["invalid"] else replay(out))


def run_boxes(root, arm, out, level):
    _, maxsize, side, threads = ARMS[arm]
    split = root / ("split3-" if arm.startswith("cyc3") else "split1-") / str(maxsize)
    boxes = sorted(split.glob("box*"), key=lambda b: int(b.name[3:]))
    if threads == 0:
        # The boxes that take components, from par1024's warm-up (9.3).
        w = json.loads((root / "pairs/par1024-0/pair.json").read_text())
        active = [b for b, r in w["par"]["boxes"].items() if r["components"] > 0]
        boxes = [b for b in boxes if b.name in active]
        threads = max(1, 16 // len(boxes))
    cache = 30 / len(boxes)
    jobs = [
        (box_argv(root, b, out / b.name, side, level, threads, cache), out / b.name)
        for b in boxes
    ]
    host = timed(jobs, boxes)
    res = {"host": host, "threads": threads, "cache_gb": cache}
    if not host["invalid"]:
        res["boxes"] = {b.name: replay(out / b.name) for b in boxes}
    return res


def pair(root, arm, n, tag=""):
    dump = ARMS[arm][0]
    out = root / "pairs" / f"{arm}-{n}{tag}"
    out.mkdir(parents=True)
    cycle = "split3-" if arm.startswith("cyc3") else "split1-"
    level_file = root / f"level-{cycle[5]}.txt"
    res = {
        "arm": arm,
        "pair": n,
        "tag": tag,
        "order": "par first" if n == 2 else "ser first",
    }
    if n != 2:
        res["ser"] = run_serial(root, dump, out / "ser")
    if not level_file.exists():
        level_file.write_text(level_of(res["ser"]["log"]))
    res["level"] = level_file.read_text().strip()
    res["par"] = run_boxes(root, arm, out / "par", res["level"])
    if n == 2:
        res["ser"] = run_serial(root, dump, out / "ser")
    res["invalid"] = res["ser"]["host"]["invalid"] + res["par"]["host"]["invalid"]
    if not res["invalid"]:
        ser, boxes = res["ser"], list(res["par"]["boxes"].values())
        res["t_ser"] = ser["minor_resync"]
        res["t_par"] = max(b["minor_resync"] for b in boxes)
        res["sum_boxes"] = sum(b["minor_resync"] for b in boxes)
        res["ratio"] = res["t_ser"] / res["t_par"]
        res["components_ratio"] = (
            sum(b["components"] for b in boxes) / ser["components"]
        )
    (out / "pair.json").write_text(json.dumps(res, indent=1) + "\n")
    short = {k: res.get(k) for k in ("level", "t_ser", "t_par", "ratio", "invalid")}
    print(arm, n, tag, json.dumps(short), flush=True)


def split_all(root):
    """Both cycles' crops with stage0.py, the cuts' figures kept."""
    for cycle, dump in (("split1-", "dump/replay"), ("split3-", "dump3")):
        for maxsize in (2048, 1024):
            out = root / cycle / str(maxsize)
            if not (out / "split.json").exists():
                subprocess.run(
                    [sys.executable, str(HERE / "stage0.py"), "split", str(root / dump), str(out)]
                    + ["--maxsize", str(maxsize)],
                    check=True, stdout=subprocess.DEVNULL,
                )  # fmt: skip


def cycle3(root):
    """7.2's construction: a serial -nmiter 2 replay's residuals with cycle 1's cards and PSFs."""
    from astropy.io import fits

    out = root / "ser2"
    out.mkdir()
    with open(out / "out.txt", "w") as log:
        subprocess.run(
            serial_argv(root, "dump/replay", out, 2),
            check=True, stdout=log, stderr=subprocess.STDOUT,
        )  # fmt: skip
    (root / "dump3").mkdir()
    for k in range(4):
        src = root / f"dump/replay/replay-{k:04d}-dirty.fits"
        data = fits.getdata(out / f"run-{k:04d}-residual.fits", memmap=False)
        fits.PrimaryHDU(data, fits.getheader(src)).writeto(
            root / f"dump3/replay-{k:04d}-dirty.fits"
        )
        psf = f"replay-{k:04d}-psf2n.fits"
        os.link(root / "dump/replay" / psf, root / "dump3" / psf)
    for f in out.glob("run-*.fits"):
        f.unlink()
    split_all(root)


def invalid(root, arm, n, tag=""):
    f = root / "pairs" / f"{arm}-{n}{tag}" / "pair.json"
    return not f.exists() or bool(json.loads(f.read_text())["invalid"])


def queue(root, arms):
    """One exclusive hold per pair, the GPU lock inside it, memory checked before queueing."""
    for arm in arms:
        for n in range(4):
            for tag in ("", "-repeat"):  # 9.5: one repeat of an invalid pair
                if tag and not invalid(root, arm, n):
                    break
                for tries in range(10):
                    now = datetime.now().astimezone()
                    if now.date().isoformat() == "2026-12-04" and 5 <= now.hour < 7:
                        raise SystemExit(
                            "too near the GPU booking of 06:05-06:45, stopped"
                        )
                    while (
                        subprocess.run([sys.executable, str(GPU), "lock-holder"],
                                       capture_output=True, text=True, check=True).stdout.strip()
                        or "gpu_run" in subprocess.run([sys.executable, str(LOCK), "status"],
                                                       capture_output=True, text=True, check=True).stdout
                    ):  # fmt: skip
                        time.sleep(60)
                    have = psutil.virtual_memory().available / GIB
                    if have >= 34:
                        break
                    print(f"{have:.1f} GiB available, 34 wanted", flush=True)
                    time.sleep(300)
                else:
                    raise SystemExit("memory short for 45 minutes, stopped")
                cmd = [
                    sys.executable,
                    str(LOCK),
                    "run",
                    "--",
                    sys.executable,
                    str(GPU),
                    "run",
                ]
                cmd += [
                    "--owner",
                    "rang",
                    "--vram",
                    "12",
                    "--hours",
                    "1",
                    "--wait-max",
                    "0.25",
                ]
                cmd += [
                    "--",
                    sys.executable,
                    str(Path(__file__)),
                    "pair",
                    str(root),
                    arm,
                    str(n),
                ]
                cmd += [tag] if tag else []
                rc = subprocess.run(cmd, check=False).returncode
                if rc:
                    raise SystemExit(f"{arm} {n}{tag}: rc {rc}")
    print("queue done", flush=True)


def collect(root, out):
    res = {
        "gemclean_sha256": hashlib.sha256(
            (root / "gemclean.exe").read_bytes()
        ).hexdigest()
    }
    res["levels"] = {f.stem: f.read_text().strip() for f in root.glob("level-*.txt")}
    for arm in ARMS:
        pairs = [
            json.loads(f.read_text())
            for f in sorted((root / "pairs").glob(f"{arm}-[0-9]*/pair.json"))
        ]
        for p in pairs:  # one digest per box's FITS, to keep the archive small
            for b in p["par"].get("boxes", {}).values():
                text = json.dumps(b.pop("fits_sha256"), sort_keys=True)
                b["fits_digest"] = hashlib.sha256(text.encode()).hexdigest()[:16]
        good = [p for p in pairs if p["pair"] > 0 and not p["invalid"]]
        entry = {"pairs": pairs, "valid_pairs": len(good)}
        if good:
            entry |= {
                "median_t_ser": statistics.median(p["t_ser"] for p in good),
                "median_t_par": statistics.median(p["t_par"] for p in good),
                "ratios": [p["ratio"] for p in good],
                "components_ratio": [p["components_ratio"] for p in good],
            }
            entry["S0"] = entry["median_t_ser"] / entry["median_t_par"]
            print(
                arm,
                len(good),
                json.dumps({k: v for k, v in entry.items() if k != "pairs"}),
            )
        res[arm] = entry
    Path(out).write_text(json.dumps(res, indent=1) + "\n")


if __name__ == "__main__":
    cmd, root, rest = sys.argv[1], Path(sys.argv[2]), sys.argv[3:]
    if cmd == "cycle3":
        cycle3(root)
    elif cmd == "pair":
        pair(root, rest[0], int(rest[1]), rest[2] if len(rest) > 2 else "")
    elif cmd == "queue":
        queue(root, rest)
    elif cmd == "collect":
        collect(root, rest[0])
