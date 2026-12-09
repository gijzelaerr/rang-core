# SPDX-License-Identifier: MIT
"""Compare two dev_bench run directories past dev_bench's own --expect.

dev_bench hashes whole JSON reports, so GeMClean's image-report.json (memory
telemetry: heap and RSS per phase, the resident-memory inputs of the memory
estimate) and the summaries that hash it differ between any two runs. This
script hashes every non-JSON file under run/ (FITS, gain stores, tables) and
compares JSON reports key by key, skipping only telemetry, timestamps, pids,
interpreter paths and the run's own directory name.

Usage: compare_runs.py MAIN_DIR BRANCH_DIR
Prints each non-volatile difference and a summary line; exit 1 on any.
"""

import glob
import hashlib
import json
import os
import re
import sys

VOLATILE = re.compile(
    r"/memory|flag_version|seconds|_bytes|rss|/date|time|/argv/|gemclean"
    r"|/pid|config_sha256|/files/|created|updated|started|finished",
    re.IGNORECASE,
)


def flat(o, p=""):
    if isinstance(o, dict):
        for k, v in o.items():
            yield from flat(v, f"{p}/{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from flat(v, f"{p}/{i}")
    else:
        yield p, o


def sha(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").digest()


def main(ma, br):
    ma, br = ma.rstrip("/"), br.rstrip("/")
    na, nb = os.path.basename(ma), os.path.basename(br)
    nj = nf = nd = 0
    for f in sorted(glob.glob(f"{ma}/run/**/*", recursive=True)):
        if not os.path.isfile(f) or "/receipts/" in f or f.endswith(".log"):
            continue  # receipts are named by their timestamp
        g = br + f[len(ma) :]
        if not os.path.exists(g):
            print("missing", g)
            nd += 1
            continue
        if f.endswith(".json"):
            with open(f) as fa, open(g) as fb:
                a, b = dict(flat(json.load(fa))), dict(flat(json.load(fb)))
            for k in sorted(set(a) | set(b)):
                x, y = a.get(k), b.get(k)
                if x == y or VOLATILE.search(k):
                    continue
                if isinstance(x, str) and isinstance(y, str):
                    if x.replace(na, nb).replace("venv-main", "venv-branch") == y:
                        continue
                    if x.replace(na, nb).replace("venv2-main", "venv2-branch") == y:
                        continue
                print(f, k, repr(x)[:90], "|", repr(y)[:90])
                nj += 1
        else:
            nf += 1
            if sha(f) != sha(g):
                print("differs", f)
                nd += 1
    print(f"{na} vs {nb}: {nf} files, {nd} differ; {nj} non-volatile JSON differences")
    return 1 if nd or nj else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
