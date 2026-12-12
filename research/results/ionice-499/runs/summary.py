"""summary.py: the tables of ../README.md from the receipts in this directory."""

import collections
import datetime as dt
import glob
import json
import re
import statistics as st
from pathlib import Path

here = Path(__file__).parent
ts = lambda s: dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ")

print("runs: wall / CPU / cgroup I/O wait (s) per stage; GB written; differences")
for f in sorted(glob.glob(str(here / "*/bench.json"))):
    b = json.loads(Path(f).read_text())
    cells = [
        f"{k} {v['seconds']:.1f}/{v['cpu_seconds']:.0f}/{v['io']['cgroup_io_some_seconds']:.1f}"
        + ("*" if v.get("note") else "")
        for k, v in b["stages"].items()
    ]
    wr = sum(v["io"]["write_gb"] for v in b["stages"].values())
    print(
        Path(f).parent.name,
        " | ".join(cells),
        f"| total {b['total_seconds']}",
        f"| copy {b['copy_seconds']} | {wr:.1f} GB | diff {b.get('differences')}",
    )

comp = collections.defaultdict(list)  # label -> (end time, seconds) per 2 GB pass
for line in (here / "comp.log").read_text().splitlines():
    p = line.split()
    comp[p[1]].append((ts(p[0]), float(p[-4])))
print("\ncompetitor, MB/s per 2 GB pass (2000 / s): passes, median, slowest")
for k, v in comp.items():
    if len(v) > 1:
        t = [x[1] for x in v]
        print(k, len(v), round(2000 / st.median(t)), round(2000 / max(t)))

print(
    "\nprobes beside the competitor: probe s, and the competitor's median MB/s in that phase"
)
for line in (here / "driver.log").read_text().splitlines():
    m = re.match(
        r"(\S+) load (\S+) .*foreign_cpu (\d+)%.*probe (\S+) (c\d) .*copied, ([\d.]+) s.*copied, ([\d.]+) s",
        line,
    )
    if not m:
        continue
    end, load, foreign, label, a, w, r = m.groups()
    w, r = float(w), float(r)
    out = f"{label} {a} write {w:.1f} s ({2000 / w:.0f} MB/s) read {r:.1f} s ({2000 / r:.0f} MB/s) load {load} foreign {foreign}%"
    passes = comp.get(f"beside-{a}{label[-1]}") if label.startswith("comp") else None
    if passes:
        # the log line is written about 2 s (the foreign-CPU sample) after the read ends
        r_end = ts(end) - dt.timedelta(seconds=2.5)
        r_start = r_end - dt.timedelta(seconds=r)
        w_start = r_start - dt.timedelta(seconds=w)

        def ph(lo, hi, passes=passes):
            """MB/s of the passes that lie at least half inside lo..hi."""
            out = []
            for t, sec in passes:
                a = t - dt.timedelta(seconds=sec)
                inside = (min(t, hi) - max(a, lo)).total_seconds()
                if inside >= sec / 2:
                    out.append(2000 / sec)
            return out

        pw, pr = ph(w_start, r_start), ph(r_start, r_end)
        out += f" | competitor during write {st.median(pw) if pw else float('nan'):.0f} ({len(pw)} passes), during read {st.median(pr):.0f} ({len(pr)})"
    print(out)
