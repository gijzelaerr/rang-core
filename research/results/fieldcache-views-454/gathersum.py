# SPDX-License-Identifier: MIT
"""Issue #454: summarise gatherlog.py's JSON lines.

Usage: python gathersum.py <log dir>

Per calibrate step and in total: reads served from the field cache, GB and
seconds, split into the reads a view could serve (one ascending run of
slots, every channel) and the others (a channel cut, out of order or
several runs); the reads per calling site; and the writes per column.
"""

import collections
import glob
import json
import os
import sys


def main(directory):
    recs = []
    for p in sorted(glob.glob(os.path.join(directory, "gather-*.jsonl"))):
        with open(p) as f:
            recs += [json.loads(line) for line in f if line.strip()]
    g = [r for r in recs if r["kind"] == "gather"]

    def viewable(r):
        whole = r["chans"] is None or (
            (r["chans"][0] in (None, 0))
            and (r["chans"][1] is None or r["chans"][1] >= r["nchan"])
            and r["chans"][2] in (None, 1)
        )
        return r["runs"] == 1 and not r["reordered"] and whole

    def line(label, rs):
        n, gb, s = (
            len(rs),
            sum(r["bytes"] for r in rs) / 1e9,
            sum(r["seconds"] for r in rs),
        )
        return f"{label:<44} {n:>6} {gb:>9.2f} {s:>8.1f}"

    print(f"{'':<44} {'reads':>6} {'GB':>9} {'s':>8}")
    print(line("all", g))
    print(line("  view possible (1 run, all channels)", [r for r in g if viewable(r)]))
    print(
        line(
            "  channel cut",
            [r for r in g if r["chans"] is not None and not viewable(r)],
        )
    )
    print(line("  out of order", [r for r in g if r["reordered"]]))
    print(line("  several runs", [r for r in g if r["runs"] > 1]))
    if any("view" in r for r in g):
        print(line("  served as views (branch)", [r for r in g if r.get("view")]))
    print("\nper step (all | view possible)")
    by = collections.defaultdict(list)
    for r in g:
        by[r["step"]].append(r)
    for step, rs in by.items():
        print(line(step, rs), "|", line("", [r for r in rs if viewable(r)])[45:])
    print("\nper column")
    by = collections.defaultdict(list)
    for r in g:
        by[r["column"]].append(r)
    for col, rs in sorted(by.items(), key=lambda kv: -sum(r["bytes"] for r in kv[1])):
        print(line(col, rs))
    print("\nper caller (first frame outside the I/O layer)")
    by = collections.defaultdict(list)
    for r in g:
        by[r["callers"][0] if r["callers"] else "-"].append(r)
    for c, rs in sorted(by.items(), key=lambda kv: -sum(r["bytes"] for r in kv[1])):
        print(line(c, rs))
    print("\nwrites of cached columns (written/deferred/dropped)")
    w = collections.Counter(
        (r["kind"], r["column"], r.get("cached", r.get("taken")))
        for r in recs
        if r["kind"] in ("written", "deferred", "dropped")
    )
    for (kind, col, flag), n in sorted(w.items()):
        print(f"  {kind:<9} {col:<16} cached/taken={flag} n={n}")


if __name__ == "__main__":
    main(sys.argv[1])
