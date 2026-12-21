# SPDX-License-Identifier: MIT
"""#65 data preparation (research/selfcal-caracal-65.md section 2).

    python prep.py base FIXTURE_MS BASE_MS      # CARACal-shaped copy: DATA = 1GC
    python prep.py smoke BASE_MS SMOKE_MS [S]   # the base's first S seconds (300)
    python prep.py arm BASE_MS RUN_MS           # a run copy with B flagged
    python prep.py score BASE_MS SCORE_MS       # a copy with all but S_B flagged

Needs python-casacore and numpy (public PyPI). FIXTURE_MS and BASE_MS are only
read (copied with cp -r first). Channel c is in B when c mod 8 is in {3, 4, 5, 6};
the scored set S_B is c mod 8 in {4, 5}.
"""

import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from casacore import tables as pt

B_MOD = (3, 4, 5, 6)
SB_MOD = (4, 5)
CHUNK = 20000


def held_out(nchan):
    return np.isin(np.arange(nchan) % 8, B_MOD)


def scored(nchan):
    return np.isin(np.arange(nchan) % 8, SB_MOD)


def copy(src, dst):
    dst = Path(dst)
    if dst.exists():
        sys.exit(f"{dst} exists")
    # resolve(): `cp -r` copies a symlink given as SRC as a symlink, and the arm would
    # then write into the shared input (caracal-compare-430.md, amendment 14).
    subprocess.run(["cp", "-r", str(Path(src).resolve()), str(dst)], check=True)
    subprocess.run(["chmod", "-R", "u+w", str(dst)], check=True)  # fixtures are r/o


def sha_files(ms):
    out = {}
    for p in sorted(Path(ms).rglob("*")):
        if p.is_file() and p.name != "table.lock":
            h = hashlib.sha256()
            with open(p, "rb") as f:
                for block in iter(lambda: f.read(1 << 24), b""):
                    h.update(block)
            out[str(p.relative_to(ms))] = h.hexdigest()
    return out


def flag_channels(ms, mask):
    """OR `mask` (per channel) into FLAG for every row and correlation."""
    t = pt.table(str(ms), readonly=False, ack=False)
    n = t.nrows()
    for r in range(0, n, CHUNK):
        k = min(CHUNK, n - r)
        f = t.getcol("FLAG", r, k)
        f[:, mask, :] = True
        t.putcol("FLAG", f, r, k)
    t.close()


def cmd_base(fixture, base):
    t0 = time.time()
    copy(fixture, base)
    t = pt.table(str(base), readonly=False, ack=False)
    t.removecols(["DATA"])
    t.renamecol("CORRECTED_DATA", "DATA")
    # WSClean needs FLAG_CATEGORY, which the fixture's writer leaves out (empty).
    desc = pt.makearrcoldesc(
        "FLAG_CATEGORY", False, ndim=3, keywords={"CATEGORY": [""]}
    )
    t.addcols(pt.maketabdesc(desc))
    cols = t.colnames()
    nrows = t.nrows()
    t.close()
    man = {
        "from": str(fixture),
        "change": "raw DATA removed; CORRECTED_DATA (D's CORRECTED_1GC) renamed DATA",
        "rows": nrows,
        "columns": cols,
        "seconds": round(time.time() - t0, 1),
        "sha256": sha_files(base),
    }
    Path(str(base) + ".manifest.json").write_text(json.dumps(man, indent=1))
    print(json.dumps({k: v for k, v in man.items() if k != "sha256"}))


def cmd_smoke(base, smoke, seconds=300.0):
    t = pt.table(str(base), ack=False)
    t0 = t.getcell("TIME", 0)
    sel = t.query(f"TIME < {t0 + float(seconds) - 1.0}")
    sel.copy(str(smoke), deep=True)
    n = sel.nrows()
    sel.close()
    t.close()
    print(json.dumps({"smoke": str(smoke), "rows": n, "seconds": seconds}))


def cmd_arm(base, run):
    copy(base, run)
    nchan = pt.table(str(Path(run) / "SPECTRAL_WINDOW"), ack=False).getcell(
        "NUM_CHAN", 0
    )
    flag_channels(run, held_out(nchan))
    print(
        json.dumps(
            {"run_ms": str(run), "held_out_channels": int(held_out(nchan).sum())}
        )
    )


def cmd_score(base, score):
    copy(base, score)
    nchan = pt.table(str(Path(score) / "SPECTRAL_WINDOW"), ack=False).getcell(
        "NUM_CHAN", 0
    )
    flag_channels(score, ~scored(nchan))
    print(
        json.dumps(
            {"score_ms": str(score), "scored_channels": int(scored(nchan).sum())}
        )
    )


if __name__ == "__main__":
    verb, *args = sys.argv[1:]
    {"base": cmd_base, "smoke": cmd_smoke, "arm": cmd_arm, "score": cmd_score}[verb](
        *args
    )
