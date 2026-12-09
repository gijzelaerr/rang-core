# SPDX-License-Identifier: MIT
"""Issue #421: medians of stage wall and CPU times per arm from bench_arms.sh."""

import json
import re
import statistics
import sys
from pathlib import Path

root = Path(sys.argv[1])  # ~/Build/tmp/20261209-lto-pgo/bench
for fx in sorted(p for p in root.iterdir() if p.is_dir()):
    runs = {}
    for d in sorted(fx.iterdir()):
        bj = d / "bench.json"
        if not d.is_dir() or not bj.exists():
            continue
        arm, _, rep = d.name.rpartition("-")
        b = json.loads(bj.read_text())
        if "total_seconds" not in b:
            continue
        rec = {}
        for st, r in b["stages"].items():
            cpu = None
            tf = d / f"{st}.time"
            if tf.exists():
                t = tf.read_text()
                u = re.search(r"User time \(seconds\): ([\d.]+)", t)
                s = re.search(r"System time \(seconds\): ([\d.]+)", t)
                if u and s:
                    cpu = float(u.group(1)) + float(s.group(1))
            rec[st] = (r["seconds"], cpu, r["rc"], r.get("max_rss_gb"))
        diffs = b.get("differences")
        runs.setdefault(arm, []).append((rep, rec, diffs))
    print(f"## {fx.name}")
    stages = None
    for arm, rs in runs.items():
        stages = stages or list(rs[0][1])
        print(f"{arm}: reps {[r[0] for r in rs]}")
        for st in stages:
            w = [r[1][st][0] for r in rs if st in r[1]]
            c = [r[1][st][1] for r in rs if st in r[1] and r[1][st][1] is not None]
            rss = [r[1][st][3] for r in rs if st in r[1] and r[1][st][3]]
            print(
                f"  {st:10s} wall {w} median {statistics.median(w):.1f}"
                f" | cpu median {statistics.median(c) if c else float('nan'):.1f}"
                f" | rss {max(rss) if rss else '-'}"
            )
        tot = [sum(v[0] for v in r[1].values()) for r in rs]
        print(f"  stages-sum wall {tot} median {statistics.median(tot):.1f}")
        for rep, _, diffs in rs:
            if diffs is not None:
                print(f"  rep {rep}: {len(diffs)} differences vs thin-1: {diffs[:8]}")
