# SPDX-License-Identifier: MIT
"""asec-521 (after cal-hot-517's): one line per run from its `time.txt` and
`run/calibrate/summary.json`, with the hashes of its table list, FLAG, the
MS's columns and file list and the faults `/usr/bin/time` counted, then the profiled runs' function seconds per
step and process (run in the run root on nash)."""

import hashlib
import json
import re
from pathlib import Path


def wall(text):
    m = re.search(r"Elapsed \(wall clock\).*: (?:(\d+):)?(\d+):([\d.]+)", text)
    return int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def num(text, key):
    return float(re.search(rf"{key}.*: ([\d.]+)", text).group(1))


def step(steps, name, key="total"):
    return sum(s["seconds"][key] for s in steps if s.get("name") == name)


TERMS = (
    "K",
    "G",
    "B",
    "extendflags",
    "Gsec",
    "Asec",
    "F",
    "Gpol",
    "Kcross",
    "Xf",
    "Df",
)
print(
    "run\twall_s\tuser_s\tsys_s\trss_gb\tread_s\tprepare_s\t"
    + "\t".join(f"{t}_s" for t in TERMS)
    + "\ttables_sha\tflag_sha\tms_sha\tfiles_sha\tminor_faults\tA_solve_s\tA_write_s"
)
for d in sorted(Path("time").glob("*")):
    if not (d / "run/calibrate/summary.json").exists():
        continue  # a run in progress
    t = (d / "time.txt").read_text()
    steps = json.loads((d / "run/calibrate/summary.json").read_text())["steps"]
    print(
        d.name,
        f"{wall(t):.1f}",
        f"{num(t, 'User time'):.1f}",
        f"{num(t, 'System time'):.1f}",
        f"{num(t, 'Maximum resident set size') / 1e6:.3f}",
        f"{sum(s['seconds'].get('read', 0) for s in steps):.1f}",
        f"{sum(s['seconds'].get('prepare', 0) for s in steps):.1f}",
        *(f"{step(steps, name):.1f}" for name in TERMS),
        hashlib.sha256((d / "tables.sha").read_bytes()).hexdigest()[:12],
        (d / "flag.sha").read_text().strip()[:12],
        hashlib.sha256((d / "ms.sha").read_bytes()).hexdigest()[:12],
        hashlib.sha256((d / "ms.files").read_bytes()).hexdigest()[:12],
        f"{num(t, 'Minor .reclaiming a frame. page faults'):.0f}",
        f"{step(steps, 'Asec', 'solve'):.1f}",
        f"{step(steps, 'Asec', 'write'):.1f}",
        sep="\t",
    )
print()
print("steps\trun\tstep\ttotal\tread\tprepare\tsolve\twrite")
for d in sorted(Path("time").glob("*-prof*")):
    steps = json.loads((d / "run/calibrate/summary.json").read_text())["steps"]
    for s in steps:
        sec = s["seconds"]
        print(
            "steps",
            d.name,
            s.get("name"),
            *(
                f"{sec.get(k, 0):.1f}"
                for k in ("total", "read", "prepare", "solve", "write")
            ),
            sep="\t",
        )
print()
print("profile\tprocess\tstep\tfunction\tcalls\tseconds")
for d in sorted(Path("time").glob("*-prof*")):
    files = sorted(d.glob("prof.*.json"), key=lambda p: int(p.name.split(".")[1]))
    for i, f in enumerate(files):
        prof = json.loads(f.read_text())
        for name, funcs in prof.items():
            for func, (calls, sec) in sorted(funcs.items(), key=lambda kv: -kv[1][1]):
                print(d.name, i, name, func, calls, f"{sec:.2f}", sep="\t")
