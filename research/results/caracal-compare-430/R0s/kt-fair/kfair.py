# SPDX-License-Identifier: MIT
"""caracal-compare-430 amendment 15: row R0s's arm K, threaded, on amendment 14's cores.

    python kfair.py run rN        # one timed run, inside an exclusive heavy_lock hold
    python kfair.py smoke         # row S0-kt (300 s cut), shared hold; times not used
    python kfair.py check MS      # the input check alone, read only
    python kfair.py evidence DIR  # threads and memory per cab of a finished run

A run: k.sh up to the held-out flags (stage, shape, phase C, snapshot; not timed), the
check of the snapshot against amendment 14's input, a full read of the MS and of
CARACal's program files, then k.sh again for phase D (CARACal's selfcal worker) under
measure.py. Exit 4: the input differs; exit 5: the neighbour load broke the rule; exit 6:
the thread gate failed; exit 7: CARACal failed (rc in result.json).
"""

import datetime
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RES = HERE.parents[1]
sys.path.insert(0, str(HERE.parent / "fair"))
import fair

O = fair.O
T = O / "20261221-tier1-K-fair"
# build.sh's venv and images, read only
C = O / "20261219-tier1-K-threaded/caracal-1717"
S0 = O / "20261214-caracal-compare-S0"
F14 = O / "20261221-fair-430"
THREADS = 15
fair.RES = HERE.parents[2]  # measure.py's parent; fair.py on main is one level off
# Amendment 14's cores. The memory policy is preferred, not bound (amendment 15.3).
fair.MASK["k"] = [
    "numactl",
    "--physcpubind=" + ",".join(map(str, range(5, 36, 2))),
    "--preferred=1",
]
ENV = {
    "CARACAL": str(C),
    "CARACAL_IMAGES": str(C / "images"),
    "PY": str(S0 / "venv/bin/python"),
    "BPY": str(S0 / "bdsf-venv/bin/python"),
}


def node_memory(path, stop):
    """Every 10 s: per NUMA node, MB of free, anonymous, shared and page-cache memory.
    Unlike the summed RSS it counts CubiCal's shared arrays once."""
    keys = ("MemFree", "AnonPages", "Shmem", "FilePages")
    with open(path, "w") as f:
        f.write("epoch\tnode\t" + "\t".join(keys) + "\n")
        while not stop.is_set():
            for n in (0, 1):
                v = {}
                for line in (
                    Path(f"/sys/devices/system/node/node{n}/meminfo")
                    .read_text()
                    .splitlines()
                ):
                    p = line.split()
                    v[p[2].rstrip(":")] = int(p[3]) // 1024
                f.write(
                    f"{time.time():.0f}\t{n}\t"
                    + "\t".join(str(v[k]) for k in keys)
                    + "\n"
                )
            f.flush()
            stop.wait(10)


def input_check(snapshot):
    """The snapshot of phase C against the input amendment 14 gave Q and R."""
    ref = json.loads((F14 / "input-check.json").read_text())["sha256"]
    got = fair.tree_sha(snapshot)
    names = ["table.f0", "table.f0_TSM0", "table.f13_TSM0", "table.f15_TSM0", "table.f16",
             "table.f16i", "table.f17", "table.f17i", "table.f14_TSM0"]  # fmt: skip
    res = {n: got.get(n) == ref.get(n) for n in names}
    res["other_files_differ"] = sorted(
        n for n in set(got) | set(ref) if n not in names and got.get(n) != ref.get(n)
    )
    if not res["table.f14_TSM0"]:  # FLAG: cell for cell when the file differs
        a = fair.pt().table(str(snapshot), ack=False)
        b = fair.pt().table(str(F14 / "K/target-flagged.ms"), ack=False)
        diff = 0
        for r in range(0, a.nrows(), 20000):
            k = min(20000, a.nrows() - r)
            diff += int((a.getcol("FLAG", r, k) != b.getcol("FLAG", r, k)).sum())
        res["flag_cells_differ"] = diff
        res["table.f14_TSM0"] = diff == 0
    res["same_input"] = all(res[n] for n in names)
    return res


def cabs(log):
    """(cab, start, end) epochs from CARACal's own job lines (host local time)."""
    at = {}
    out = []
    for m in re.finditer(
        r"CARACal\.Stimela\.(\S+) INFO: job (started|complete) at (\S+ [\d:.]+)", log
    ):
        t = datetime.datetime.fromisoformat(m[3]).timestamp()
        if m[2] == "started":
            at[m[1]] = t
        elif m[1] in at:
            out.append((m[1], at.pop(m[1]), t))
    return out


def evidence(k):
    k = Path(k)
    m = json.loads((k / "measure.json").read_text())
    t0 = datetime.datetime.strptime(m["started"], "%Y-%m-%dT%H:%M:%S%z").timestamp()
    s = [(t0 + a, rss, own) for a, rss, _, own in m["samples"]]
    log = (k / "out/phase-D.log").read_text(errors="replace")
    mem = [x.split("\t") for x in (k / "node-memory.tsv").read_text().splitlines()[1:]]
    logs = sorted((k / "output/continuum/selfcal_products").glob("*_cubical.log"))
    text = "\n".join(p.read_text(errors="replace") for p in logs)
    res = {
        "argv_nthread": len(
            re.findall(rf"Running gocubical.*--dist-nthread {THREADS}\b", log)
        ),
        "log_nthread": len(
            re.findall(rf"multi-process mode: .* --dist-nthread {THREADS}\b", text)
        ),
        "no_tbb_lines": text.count("Cannot use TBB"),
        "cubical_logs": len(logs),
        "parallelism": sorted(set(re.findall(r"multi-process mode: .*", text))),
        "wsclean_argv": re.findall(r"running WSClean: (wsclean .*)", log),
        "cabs": [],
    }
    for name, a, b in cabs(log):
        x = [(rss, own) for t, rss, own in s if a <= t <= b]
        own = [o for _, o in x]
        c = {"cab": name, "wall_s": round(b - a, 1)}
        if own:
            c.update(
                cpu_s=round(sum(own)),
                mean_cores=round(sum(own) / len(own), 2),
                p95_cores=sorted(own)[int(0.95 * (len(own) - 1))],
                share_over_2_cores=round(sum(o > 2 for o in own) / len(own), 3),
                share_over_8_cores=round(sum(o > 8 for o in own) / len(own), 3),
                peak_rss_gb=round(max(r for r, _ in x) / 1e9, 1),
            )
        for n in ("0", "1"):
            v = [
                int(r[3]) + int(r[4])
                for r in mem
                if r[1] == n and a <= float(r[0]) <= b
            ]
            if v:
                c[f"node{n}_anon_shmem_peak_gb"] = round(max(v) * 1048576 / 1e9, 1)
                c[f"node{n}_file_pages_peak_gb"] = round(
                    max(int(r[5]) for r in mem if r[1] == n and a <= float(r[0]) <= b)
                    * 1048576
                    / 1e9,
                    1,
                )
        res["cabs"].append(c)
    want = 2
    res["threaded"] = (
        res["argv_nthread"] == want
        and res["log_nthread"] == want
        and res["no_tbb_lines"] == 0
    )
    return res


def one(name, row, mask, check):
    root = T / name
    k = root / "K"
    if root.exists():
        sys.exit(f"{root} exists: an earlier try, look at it first")
    root.mkdir(parents=True)
    k.mkdir()
    env = dict(os.environ, **ENV)
    prep = [*fair.MASK[mask], "bash", RES / "k.sh", row, root]
    fair.log("prep", name, row)
    fair.sh(prep, env=dict(env, K_PREP="1"))
    (corr,) = [p for p in (k / "msdir").glob("*-corr.ms") if p.is_dir()]
    if corr.is_symlink() or (k / "target-flagged.ms").is_symlink():
        sys.exit("the MS is not a real copy")
    if check:
        chk = input_check(k / "target-flagged.ms")
        fair.dump(k / "input-check.json", chk)
        fair.log("input", json.dumps(chk))
        if not chk["same_input"]:
            sys.exit(4)
    fair.sh(["sync", "-f", corr])
    images = [p.resolve() for p in sorted((C / "images").glob("*.sif"))
              if re.search(r"casa_|cubical|wsclean", p.name)]  # fmt: skip
    fair.preread(mask, corr, C / "venv/lib", *images)
    stop = threading.Event()
    th = threading.Thread(target=node_memory, args=(k / "node-memory.tsv", stop))
    th.start()
    try:
        r = fair.measured(name, k, mask, ["bash", RES / "k.sh", row, root], ENV)
    except SystemExit:
        r = json.loads((k / "result.json").read_text())
    finally:
        stop.set()
        th.join()
    try:
        ev = evidence(k)
        fair.dump(k / "evidence.json", ev)
        fair.log("evidence", json.dumps(ev))
    except (OSError, ValueError) as e:  # a run that failed early has no cab to read
        ev = {"threaded": False, "error": repr(e)}
    if r["rc"]:
        sys.exit(7)
    if not ev["threaded"]:
        fair.log("THREAD-GATE", name)
        sys.exit(6)
    if r["neighbour_mean"] > fair.MAX_NEIGHBOUR:
        fair.log("NEIGHBOUR-LOAD", name, r["neighbour_mean"])
        sys.exit(5)


if __name__ == "__main__":
    what, *a = sys.argv[1:]
    if what == "run":
        fair.need(100)
        one(a[0], os.environ.get("KROW", "R0s-kt"), "k", True)
    elif what == "smoke":
        fair.need(20)
        one("smoke", "S0-kt", "k", False)
    elif what == "check":
        print(json.dumps(input_check(a[0]), indent=1))
    else:
        print(json.dumps(evidence(a[0]), indent=1))
