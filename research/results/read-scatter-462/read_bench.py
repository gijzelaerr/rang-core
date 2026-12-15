# SPDX-License-Identifier: MIT
"""Read benchmark of `RANG_READ_SCATTER` (issue #462), for glacier.

`python read_bench.py <ms> <out.json> [pairs] [repeats] [arms]` reads columns of a
Measurement Set through `rang._core.MsTable` in the patterns of
`research/results/reader-reuse/read_micro.py` (#439): `range` (DATA, FLAG,
WEIGHT_SPECTRUM in 8,000-row ranges), `rows` (DATA and FLAG by `read_rows`
for 8 blocks of baselines) and `rows_slice` (DATA for the same blocks, a
quarter of the channels). Numeric tiled columns read for ascending rows go
through `read_pieces`, which the variable switches off Unix.

Each arm runs in its own process (the core reads the variable once), the
arms interleaved `pairs` times (default 3): `off` (unset, the span read and
copy) then `on` (`RANG_READ_SCATTER=1`, one positioned read per run of
pieces). Per pattern it records the read calls' wall, user and system
seconds (`os.times`, so it runs on Windows) over `repeats` warm runs after
one cold run, and the SHA-256 of the bytes read: both arms must give the
same hashes, which the summary checks. On Unix the variable changes
nothing (the vectored read is used either way); the arms then measure noise.

`arms` (issue #529) is a comma-separated list of values of the variable,
`off` for unset; the default `off,1` is the #462 pair (`on` in its JSON).
For the per-tile choice: `off,1,auto:0.25,auto,auto:0.75`.
"""

import hashlib
import json
import os
import subprocess
import sys
import time

PATTERNS = ("range", "rows", "rows_slice")


def child(ms, repeats):
    import numpy as np
    from rang import _core

    t = _core.MsTable(ms)
    desc = json.loads(t.describe())
    nrows = desc["nrows"]
    names = {c["name"] for c in desc["columns"]}
    a1 = np.frombuffer(t.read("ANTENNA1", 0, 0)[0], np.int32)
    a2 = np.frombuffer(t.read("ANTENNA2", 0, 0)[0], np.int32)
    nant = int(max(a1.max(), a2.max())) + 1
    bl = a1.astype(np.int64) * nant + a2
    blocks = np.array_split(np.unique(bl), 8)
    block_rows = [np.flatnonzero(np.isin(bl, b)).astype(np.uint64) for b in blocks]
    nchan = t.read("DATA", 0, 1)[2][-1]
    acc = [0.0, 0.0, 0.0]

    def timed(fn, *args):
        a, ta = time.perf_counter(), os.times()
        value = fn(*args)
        b, tb = time.perf_counter(), os.times()
        acc[0] += b - a
        acc[1] += tb.user - ta.user
        acc[2] += tb.system - ta.system
        return value

    def reads(name):
        if name == "range":
            for col in ("DATA", "FLAG", "WEIGHT_SPECTRUM"):
                if col in names:
                    for s in range(0, nrows, 8000):
                        yield t.read, (col, s, min(8000, nrows - s))
        elif name == "rows":
            for rows in block_rows:
                for col in ("DATA", "FLAG"):
                    yield t.read_rows, (col, rows)
        else:
            q = nchan // 4
            for rows in block_rows:
                yield t.read_rows, ("DATA", rows, [(q, q)])

    out = {}
    for name in PATTERNS:
        runs = []
        for _ in range(repeats + 1):
            h = hashlib.sha256()
            acc[:] = [0.0, 0.0, 0.0]
            n = 0
            for fn, args in reads(name):
                b = timed(fn, *args)[0]
                h.update(b)
                n += len(b)
            runs.append(
                {
                    "wall": round(acc[0], 3),
                    "user": round(acc[1], 3),
                    "sys": round(acc[2], 3),
                    "bytes": n,
                    "sha256": h.hexdigest(),
                }
            )
        out[name] = {"cold": runs[0], "warm_runs": runs[1:]}
    return out


def main(argv):
    if len(argv) > 1 and argv[1] == "--child":
        json.dump(child(argv[2], int(argv[3])), sys.stdout)
        return 0
    ms, out = argv[1], argv[2]
    pairs = int(argv[3]) if len(argv) > 3 else 3
    repeats = int(argv[4]) if len(argv) > 4 else 3
    arms = argv[5].split(",") if len(argv) > 5 else ["off", "1"]
    result = {"ms": ms, "platform": sys.platform, "arms": arms, "runs": []}
    for pair in range(pairs):
        for arm in arms:
            env = dict(os.environ)
            env.pop("RANG_READ_SCATTER", None)
            if arm != "off":
                env["RANG_READ_SCATTER"] = arm
            got = subprocess.run(
                [
                    sys.executable,
                    os.path.abspath(__file__),
                    "--child",
                    ms,
                    str(repeats),
                ],
                env=env,
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            patterns = json.loads(got.stdout)
            result["runs"].append({"pair": pair, "arm": arm, "patterns": patterns})
            walls = {
                k: [r["wall"] for r in v["warm_runs"]] for k, v in patterns.items()
            }
            print(pair, arm, walls, flush=True)
    hashes = {name: set() for name in PATTERNS}
    for r in result["runs"]:
        for name, v in r["patterns"].items():
            hashes[name] |= {w["sha256"] for w in v["warm_runs"] + [v["cold"]]}
    result["identical"] = all(len(h) == 1 for h in hashes.values())
    print("identical:", result["identical"], flush=True)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(result, fh, indent=1)
    return 0 if result["identical"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
