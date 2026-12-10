# SPDX-License-Identifier: MIT
"""Issue #78 measurement: tabulate `readlog.py`'s logs.

    python readsum.py fields MS OUT.npy   # FIELD_ID of MS, before the run
    python readsum.py sum LOGDIR          # the tables, to stdout

`sum` reads the calibrate process's log only and prints, per calibrate step
(`-`: before the first step): the MS reads of the main table by column
and field set (count, GB, seconds; fills apart), the cache fills (count, GB,
seconds, of which the scratch writes) and the reads served by the cache
(count, GB, seconds); then the totals per field and column over the stage,
which show whether any field's column is read from the MS more than once.
"""

import collections
import glob
import json
import os
import sys

import numpy as np


def fields(ms, out):
    from rang import core_ms

    with core_ms.open_table(ms) as t:
        np.save(out, np.asarray(t.getcol("FIELD_ID"), np.int32))


def load(logdir):
    """The records of the calibrate process: the log file (one per
    `rang-core` process) with calibrate steps in it; the flag stage's
    process (dev-smoke) has none and is left out."""
    recs = []
    for p in sorted(glob.glob(os.path.join(logdir, "reads-*.jsonl"))):
        with open(p) as f:
            part = [json.loads(line) for line in f if line.strip()]
        if any(r["kind"] == "step" for r in part):
            recs.extend(part)
    return recs


def summarise(logdir):
    recs = load(logdir)
    steps = []
    per = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0, 0.0]))
    totals = collections.defaultdict(lambda: [0, 0, 0.0, 0, 0])  # (field, column)
    for r in recs:
        s = r["step"]
        if s not in steps:
            steps.append(s)
        k = r["kind"]
        if k == "ms":
            if r["fields"] is None:  # subtables
                key = ("sub", r["table"])
            else:
                f = ",".join(map(str, r["fields"]))
                key = ("ms-fill" if r["fill"] else "ms", f"{r['column']} [{f}]")
                for fid in r["fields"]:
                    t = totals[(fid, r["column"])]
                    t[0] += 1
                    t[3] += int(r["fill"])
                    if len(r["fields"]) == 1:
                        t[1] += r["bytes"]
                        t[2] += r["seconds"]
                    else:
                        t[4] += 1
        elif k == "fill":
            key = ("fill", f"{r['column']} [{r['field']}]")
        elif k == "gather":
            key = ("gather", r["column"])
        else:
            continue
        acc = per[s][key]
        acc[0] += 1
        acc[1] += r.get("bytes", 0)
        acc[2] += r.get("seconds", 0.0)
        if k == "fill":
            per[s][("fill-put", key[1])][2] += r["put"]
            per[s][("fill-put", key[1])][0] += 1
    grand = collections.defaultdict(lambda: [0, 0, 0.0])
    for s in steps:
        print(f"== {s}")
        for (kind, what), (n, b, sec) in sorted(per[s].items()):
            print(f"  {kind:9s} {what:40s} n {n:6d} {b / 1e9:8.2f} GB {sec:8.1f} s")
            g = grand[kind]
            g[0] += n
            g[1] += b
            g[2] += sec
    print("== stage totals by kind")
    for kind, (n, b, sec) in sorted(grand.items()):
        print(f"  {kind:9s} n {n:6d} {b / 1e9:8.2f} GB {sec:8.1f} s")
    print("== MS reads per (field, column) over the stage")
    print("  (reads, of which fills, single-field GB and s, multi-field reads)")
    for (fid, col), (n, b, sec, nfill, nmulti) in sorted(totals.items()):
        print(
            f"  field {fid:3d} {col:18s} reads {n:5d} fills {nfill:3d}"
            f" {b / 1e9:8.2f} GB {sec:8.1f} s multi {nmulti}"
        )


if __name__ == "__main__":
    if sys.argv[1] == "fields":
        fields(sys.argv[2], sys.argv[3])
    else:
        summarise(sys.argv[2])
