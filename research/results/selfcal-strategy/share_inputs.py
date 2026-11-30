# SPDX-License-Identifier: MIT
"""Share the cut's read-only input columns between the arms (amendment 5).

    python share_inputs.py link SRC.ms DST.ms [DST.ms ...]
    python share_inputs.py hash SRC.ms OUT.json

`link` replaces DST's data files of DATA and CORRECTED_1GC with hard links to
SRC's (the same storage manager, sequence number and size required; nothing
else is touched). No arm writes these columns (selfcal reads CORRECTED_1GC and
writes MODEL_DATA and CORRECTED_DATA), and the build's writer reads DATA's
layout, so the column stays. `hash` writes the SHA-256 of SRC's two files; it
is taken before the arms and again before the read, and a change means every
arm is "not run".
"""

import hashlib
import json
import os
import sys
from datetime import datetime
from pathlib import Path

COLUMNS = ("DATA", "CORRECTED_1GC")


def files(ms):
    from casacore import tables as ct

    t = ct.table(str(ms), ack=False)
    out = {}
    for v in t.getdminfo().values():
        for c in COLUMNS:
            if v["COLUMNS"] == [c]:
                if v["TYPE"] != "TiledColumnStMan":
                    raise SystemExit(f"{ms}: {c} is in {v['TYPE']}")
                out[c] = Path(ms) / f"table.f{v['SEQNR']}_TSM0"
    t.close()
    if set(out) != set(COLUMNS):
        raise SystemExit(f"{ms}: columns {sorted(out)}")
    return out


def link(src, dsts):
    fs = files(src)
    for dst in dsts:
        fd = files(dst)
        for c in COLUMNS:
            a, b = fs[c], fd[c]
            if a.name != b.name or a.stat().st_size != b.stat().st_size:
                raise SystemExit(f"{dst}: {c} differs in layout ({a.name}, {b.name})")
            if a.stat().st_ino == b.stat().st_ino:
                continue
            tmp = b.with_name(b.name + ".link")
            os.link(a, tmp)
            os.replace(tmp, b)
            print(f"linked {b} -> {a}")


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 24):
            h.update(chunk)
    return h.hexdigest()


def hash_(src, out):
    rec = {"time": datetime.now().astimezone().isoformat(timespec="seconds")}
    for c, p in files(src).items():
        rec[c] = {"file": str(p), "sha256": sha(p), "links": p.stat().st_nlink}
    Path(out).write_text(json.dumps(rec, indent=1) + "\n")
    print(json.dumps(rec))


if __name__ == "__main__":
    if sys.argv[1] == "link":
        link(sys.argv[2], sys.argv[3:])
    elif sys.argv[1] == "hash":
        hash_(sys.argv[2], sys.argv[3])
    else:
        raise SystemExit(__doc__)
