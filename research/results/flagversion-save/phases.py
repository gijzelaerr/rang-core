# SPDX-License-Identifier: MIT
"""Summarise probe/<arm>/phases.json (probe.py) and apply.time per arm.

    python phases.py <run root>/probe > phases.log

Columns (wall s): the apply command (/usr/bin/time), the flag backup
(`flagversions.save`, all calls), of which the version table's creation
(`_create`), the read-back (`_differs` on main, `_read_back` on the
branch), the save's process CPU (all threads), the rename, directory fsync
and list line (with the branch's fsync of the version's files), and the
version's flushes; `WriteBack.begin` (the backup
plus the open); the output column's `ensure_column`; the writer on the MS
(`WriteBack.write` and `write_flags`, and the CPU of their putcols); the
chunk loop's compute (worker thread); P's angles; peak RSS (GiB).
"""

import json
import re
import sys
from pathlib import Path


def part(parts, pred, i=1):
    return sum(v[i] for k, v in parts.items() if pred(k.split("/")))


def main(root):
    rows = []
    for d in sorted(Path(root).iterdir()):
        f = d / "phases.json"
        if not f.exists():
            continue
        p = json.loads(f.read_text())["parts"]
        t = (d / "apply.time").read_text()
        wall = re.search(r"Elapsed \(wall clock\) time .*: (\S+)", t).group(1)
        m, s = wall.split(":")[-2:]
        wall = int(m) * 60 + float(s)
        rss = int(re.search(r"Maximum resident set size \(kbytes\): (\d+)", t).group(1))
        rows.append(
            (
                d.name,
                wall,
                part(p, lambda k: k[-1] == "fv.save"),
                part(p, lambda k: k[-1] == "fv.create"),
                part(p, lambda k: k[-1] in ("fv.differs", "fv.read_back")),
                part(p, lambda k: k[-1] == "fv.save", 3),
                part(
                    p,
                    lambda k: (
                        k[-1]
                        in ("os.replace", "fv.fsync_dir", "fv.fsync_tree", "fv.list")
                        and "fv.fsync_tree" not in k[:-1]
                    ),
                ),
                part(p, lambda k: k[-1] == "flush" and "fv.save" in k),
                part(p, lambda k: k[-1] == "wb.begin"),
                part(p, lambda k: k[-1] == "wb.ensure_column"),
                part(p, lambda k: k[-1] in ("wb.write", "wb.write_flags")),
                part(
                    p,
                    lambda k: (
                        k[-1].startswith("putcol[ms:")
                        and k[-2] in ("wb.write", "wb.write_flags")
                    ),
                    2,
                ),
                part(p, lambda k: k[-1] == "compute_chunk"),
                part(p, lambda k: k[-1] == "angles"),
                rss / 2**20,
            )
        )
    print(
        "arm | apply wall | fv.save | fv.create | read-back | fv.save CPU | "
        "sync+rename+list | fv flush | wb.begin | "
        "ensure_column | MS writes | putcol CPU | compute | angles | peak RSS GiB"
    )
    for r in rows:
        print(r[0], *(f"{x:.2f}" for x in r[1:]), sep=" | ")


if __name__ == "__main__":
    main(sys.argv[1])
