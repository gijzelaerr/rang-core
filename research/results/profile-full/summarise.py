# SPDX-License-Identifier: MIT
"""Summarise the 2026-12-09 full-size profile chain (research/profile-flag-image.md).

usage: python summarise.py <run root copy> <out dir>

<run root copy> holds, per stage directory (flag-spy, apply, image-spy):
time.txt (GNU time -v), procmon.tsv and procmon.threads.tsv (procmon.py) and,
for flag and image, spy.txt (py-spy raw, --native --idle --threads
--subprocesses). Writes <out>/<stage>.txt (tables) and <out>/summary.json.

py-spy samples Python threads only: the rayon workers of the Rust core are not
in spy.txt. Their CPU comes from procmon.threads.tsv; the main thread's time
waiting on them (a rayon latch) is the wall the parallel Rust kernels take.
"""

import json
import re
import sys
from collections import Counter
from pathlib import Path

root, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
STAGES = {"flag": "flag-spy", "apply": "apply", "image": "image-spy"}
IO_READ = {"read", "pread64", "preadv", "preadv2"}
IO_WRITE = {
    "write",
    "pwrite64",
    "pwritev",
    "fsync",
    "fdatasync",
    "rename",
    "open64",
    "openat",
    "close",
    "unlink",
    "ftruncate",
    "fallocate",
}
MEM = {"brk", "munmap", "mmap", "mmap64", "madvise", "mremap"}


def gnu_time(path):
    t = {}
    for line in path.read_text().splitlines():
        k, _, v = line.strip().rpartition(": ")
        t[k] = v
    h = [float(x) for x in t["Elapsed (wall clock) time (h:mm:ss or m:ss)"].split(":")]
    wall = h[0] * 3600 + h[1] * 60 + h[2] if len(h) == 3 else h[0] * 60 + h[1]
    return {
        "wall_s": wall,
        "user_s": float(t["User time (seconds)"]),
        "sys_s": float(t["System time (seconds)"]),
        "max_rss_gb": int(t["Maximum resident set size (kbytes)"]) * 1024 / 1e9,
        "minor_faults": int(t["Minor (reclaiming a frame) page faults"]),
        "fs_in_gb": int(t["File system inputs"]) * 512 / 1e9,
        "fs_out_gb": int(t["File system outputs"]) * 512 / 1e9,
    }


def procmon(d):
    rows = [line.split("\t") for line in (d / "procmon.tsv").read_text().splitlines()]
    head, rows = rows[0], [dict(zip(rows[0], map(float, r))) for r in rows[1:]]
    # the last sample can be after the children exited (the tree shrinks):
    # take maxima of the cumulative columns
    # the tree shrinks when the children exit: make the cumulative columns
    # monotone (running maximum) before differencing
    for k in ("user_s", "sys_s", "main_cpu_s", "workers_cpu_s", "read_gb", "write_gb"):
        m = 0.0
        for r in rows:
            m = r[k] = max(m, r[k])
    last = {k: max(r[k] for r in rows) for k in head}
    threads = [
        line.split("\t")
        for line in (d / "procmon.threads.tsv").read_text().splitlines()[1:]
    ]
    per = [
        {
            "process": p,
            "thread": t,
            "n": int(n),
            "cpu_s": float(u) + float(s),
            "sys_s": float(s),
        }
        for _, p, t, n, u, s in threads
    ]
    # a timeline in 10 equal parts
    T = rows[-1]["t"]
    tl, prev = [], rows[0]
    for i in range(1, 11):
        cut = [r for r in rows if r["t"] <= T * i / 10]
        r = cut[-1]
        dt = max(r["t"] - prev["t"], 1e-9)
        tl.append(
            {
                "t_end_s": round(r["t"]),
                "cores": round(
                    ((r["user_s"] + r["sys_s"]) - (prev["user_s"] + prev["sys_s"]))
                    / dt,
                    2,
                ),
                "main_cores": round((r["main_cpu_s"] - prev["main_cpu_s"]) / dt, 2),
                "read_mb_s": round((r["read_gb"] - prev["read_gb"]) * 1e3 / dt, 1),
                "write_mb_s": round((r["write_gb"] - prev["write_gb"]) * 1e3 / dt, 1),
                "rss_gb": r["rss_gb"],
                "load1": r["load1"],
            }
        )
        prev = r
    return {
        "read_gb": last["read_gb"],
        "write_gb": last["write_gb"],
        "peak_rss_gb_sampled": last["rss_gb"],
        "load1_mean": sum(r["load1"] for r in rows) / len(rows),
        "threads": per,
        "timeline": tl,
    }


def frame_name(f):
    name = f.split(" (")[0]
    name = re.sub(r"::h[0-9a-f]{16}$", "", name)
    loc = re.search(r"\(([^()]*)\)$", f)
    loc = loc.group(1) if loc else ""
    loc = re.sub(r"^.*/(rang|site-packages)/", "", loc)
    return f"{name[-70:]} ({loc[-40:]})" if loc else name[-70:]


def is_rust(f):
    return ".rs" in f or "::" in f.split(" (")[0]


def is_libc(f):
    return "libc.so" in f


PHASES = {  # (label, regex on a frame), first match from the top of the list wins
    "flag": [
        ("flag kernel (rang_core_flag_rows, rayon)", r"flag_rows \(rang/core_flag"),
        (
            "MS read of DATA and FLAG per block (getcol_rows)",
            r"read_rows \(rang/core_chunks",
        ),
        ("FLAG write per block (putcol, flush, fsync)", r"WriteBack.write_flags"),
        (
            "flag version save before the write (read FLAG, write, read back)",
            r"WriteBack.begin",
        ),
        (
            "whole-FLAG hash and fractions after the strategy",
            r"stage_flag \(rang/core_pipeline.py:15(8|9)\d",
        ),
        ("block planning and the rest of the task", r"run \(rang/core_tasks"),
    ],
    "image": [
        ("MS read (read_ms_sink)", r"read_ms_sink|read_column|read_rows \(ms.rs"),
        ("FITS write", r"gridder_to_fits|write_fits"),
        ("rayon parallel sections (gridding, FFT, minor loop)", r"wait_and_reset"),
    ],
}


def spy(d, process_hint, phases):
    """Main-thread samples of the process whose stacks contain process_hint."""
    procs = Counter()
    samples = []
    with open(d / "spy.txt", errors="replace") as fh:
        lines_ = fh.readlines()
    for line in lines_:
        stack, _, n = line.rstrip("\n").rpartition(" ")
        try:
            n = int(n)
        except ValueError:
            continue
        fr = stack.split(";")
        # a child of --subprocesses carries its parent's process frame first
        proc = next((f for f in reversed(fr) if f.startswith("process ")), "?")
        procs[proc] += n
        samples.append(
            (proc, [f for f in fr if not f.startswith(("process ", "thread "))], n)
        )
    target = Counter()
    for proc, fr, n in samples:
        if any(process_hint in f for f in fr):
            target[proc] += n
    proc = target.most_common(1)[0][0]
    rows = [(fr, n) for p, fr, n in samples if p == proc]
    total = sum(n for _, n in rows)
    cat, owner, incl, leaf, path, phase = (Counter() for _ in range(6))
    for fr, n in rows:
        ph = next(
            (lab for lab, rx in phases if any(re.search(rx, f) for f in fr)), "other"
        )
        phase[ph] += n
        lf = fr[-1] if fr else "?"
        lname = lf.split(" (")[0]
        if any(
            "wait_and_reset" in f or "LockLatch" in f or "latch.rs" in f for f in fr
        ):
            c = "wait: Rust kernel on rayon workers"
        elif lname in ("wait4", "waitpid"):
            c = "wait: child process"
        elif lname in IO_READ:
            c = "I/O: read syscall"
        elif lname in IO_WRITE:
            c = "I/O: write, fsync, rename, open"
        elif (
            lname in MEM
            or (is_libc(lf) and lname.startswith("0x"))
            or any(
                k in lf
                for k in ("alloc", "extend_with", "from_elem", "realloc", "dealloc")
            )
        ):
            c = "memory: zero-fill, copy, alloc, free"
        elif is_rust(lf):
            c = "Rust compute on the main thread"
        else:
            c = "Python and NumPy on the main thread"
        cat[c] += n
        own = next((f for f in reversed(fr) if not is_libc(f)), "")
        owner["Rust" if is_rust(own) else "Python/NumPy"] += n
        for f in {frame_name(x) for x in fr if not is_libc(x)}:
            incl[f] += n
        leaf[frame_name(lf)] += n
        py = [frame_name(f) for f in fr if ".py:" in f and "rang" in f]
        rs = [frame_name(f) for f in fr if is_rust(f)]
        path[" > ".join(py[-2:]) + (" > " + rs[0] if rs else "") + " | " + c] += n
    share = lambda C, k=15: [
        [round(100 * v / total, 2), f] for f, v in C.most_common(k)
    ]
    deep = [
        f
        for f in incl
        if not f.startswith(
            (
                "<module>",
                "main (",
                "dispatch",
                "_pipeline",
                "execute (",
                "run (core_tasks",
            )
        )
    ]
    return {
        "process": proc[:60],
        "main_thread_samples": total,
        "phases": share(phase, 10),
        "categories": share(cat, 10),
        "owner": share(owner, 3),
        "inclusive_top": [
            [round(100 * incl[f] / total, 2), f]
            for f in sorted(deep, key=lambda f: -incl[f])[:15]
        ],
        "self_top": share(leaf, 12),
        "paths_top": share(path, 12),
    }


def stage_timers(stage, d):
    """The stage's own timers: flag's per-group core seconds, GeMClean's
    phase seconds (py-spy cannot see inside the rayon workers)."""
    if stage == "flag":
        g = json.loads((d / "run/flag/summary.json").read_text())["groups"]
        return {
            "flag_rows_core_seconds_sum": sum(x["core_seconds"] for x in g),
            "groups": len(g),
            "rows": sum(x["rows"] for x in g),
        }
    if stage == "image":
        r = json.loads(next(d.glob("run/image/*/image-report.json")).read_text())
        return {
            "seconds": r["seconds"],
            "clean_seconds": r["run"]["seconds"],
            "multiscale_seconds": r["multiscale"][0]["seconds"],
            "major_cycles": r["run"]["major_cycles"],
            "components": r["run"]["components"],
            "peak_memory_gb": r["peak_memory_bytes"] / 1e9,
            "threads": r["threads"],
        }
    return {}


summary = {}
for stage, sub in STAGES.items():
    d = root / sub
    s = {"time": gnu_time(d / "time.txt"), "procmon": procmon(d)}
    t, p = s["time"], s["procmon"]
    s["cpu_s"] = t["user_s"] + t["sys_s"]
    s["mean_cores"] = s["cpu_s"] / t["wall_s"]
    s["read_mb_s"] = p["read_gb"] * 1e3 / t["wall_s"]
    s["write_mb_s"] = p["write_gb"] * 1e3 / t["wall_s"]
    s["timers"] = stage_timers(stage, d)
    spy_cpu = sum(x["cpu_s"] for x in p["threads"] if x["process"] == "py-spy")
    s["mean_cores_without_py_spy"] = (s["cpu_s"] - spy_cpu) / t["wall_s"]
    main_cpu = sum(
        x["cpu_s"]
        for x in p["threads"]
        if x["thread"] == "main" and x["process"] in ("rang-core", "python")
    )
    s["main_thread_cpu_s"] = main_cpu
    if (d / "spy.txt").exists():
        s["spy"] = spy(
            d, "rang/gemclean.py" if stage == "image" else "stage_flag", PHASES[stage]
        )
        q = s["spy"]
        # off-CPU time of the main thread outside the rayon waits: blocked
        # I/O, page-cache waits and scheduling (wall at 25 or 10 Hz samples)
        hz = 25 if stage == "flag" else 10
        own = q["main_thread_samples"] / hz
        latch = next(v for v, c in q["categories"] if c.startswith("wait: Rust")) / 100
        child = (
            next((v for v, c in q["categories"] if c == "wait: child process"), 0) / 100
        )
        busy = own * (1 - latch - child)
        cpu = p["threads"]
        proc_main = [
            x["cpu_s"]
            for x in cpu
            if x["thread"] == "main"
            and x["process"] in (("python",) if stage == "image" else ("rang-core",))
        ]
        q["main_wall_outside_rayon_s"] = busy
        q["main_cpu_s"] = sum(proc_main)
        q["main_off_cpu_s"] = busy - sum(proc_main)
    summary[stage] = s
    lines = [
        (
            f"== {stage}: wall {t['wall_s']:.0f} s, CPU {s['cpu_s']:.0f} s (user {t['user_s']:.0f}, "
            f"sys {t['sys_s']:.0f}), mean cores {s['mean_cores']:.2f}, peak RSS {t['max_rss_gb']:.1f} GB"
        ),
        (
            f"   read {p['read_gb']:.1f} GB ({s['read_mb_s']:.1f} MB/s over the wall), written "
            f"{p['write_gb']:.1f} GB ({s['write_mb_s']:.1f} MB/s), minor faults {t['minor_faults']:,}, "
            f"mean load1 {p['load1_mean']:.1f} (36 cores)"
        ),
        f"   mean cores without py-spy's own CPU {s['mean_cores_without_py_spy']:.2f}",
        f"   stage timers {json.dumps(s['timers'])}",
        "-- CPU by thread (procmon)",
    ]
    lines += [
        f"   {x['cpu_s']:9.0f} s (sys {x['sys_s']:7.0f})  {x['process']} {x['thread']} x{x['n']}"
        for x in p["threads"]
    ]
    lines.append(
        "-- timeline (tenths of the wall): t_end cores main_cores read_MB/s write_MB/s rss_GB load1"
    )
    lines += [
        f"   {x['t_end_s']:6d} {x['cores']:6.2f} {x['main_cores']:5.2f} {x['read_mb_s']:7.1f} "
        f"{x['write_mb_s']:7.1f} {x['rss_gb']:6.2f} {x['load1']:5.1f}"
        for x in p["timeline"]
    ]
    if "spy" in s:
        q = s["spy"]
        lines.append(
            f"-- py-spy main thread of {q['process']}: {q['main_thread_samples']} samples; "
            f"main-thread wall outside rayon waits {q['main_wall_outside_rayon_s']:.0f} s, "
            f"main-thread CPU {q['main_cpu_s']:.0f} s, off-CPU {q['main_off_cpu_s']:.0f} s"
        )
        for key, title in (
            ("phases", "wall by phase (first matching frame)"),
            ("categories", "wall by category"),
            ("owner", "wall by owner of the leaf"),
            ("inclusive_top", "inclusive (rang and Rust frames below the CLI)"),
            ("self_top", "self (leaf frame)"),
            ("paths_top", "call paths"),
        ):
            lines.append(f"-- {title}, % of main-thread wall")
            lines += [f"   {v:6.2f}  {f}" for v, f in q[key]]
    (out / f"{stage}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
(out / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
