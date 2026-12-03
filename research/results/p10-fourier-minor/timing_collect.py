# SPDX-License-Identifier: MIT
"""The rule of research/p10-fourier-minor.md 9.5 on the runs of timing_run.sh:
timing_collect.py ROOT OUT.json (the records of every run, the ratios, the hashes)."""

import json
import sys
from pathlib import Path
from statistics import median

root, out = Path(sys.argv[1]), Path(sys.argv[2])
here = Path(__file__).parent
runs = {}
for f in sorted(root.glob("runs/*/record.json")):
    runs[f.parent.name] = json.loads(f.read_text())
archive = json.loads((here.parent / "multiscale-memlimit" / "records.json").read_text())


def invalid(v):
    """The amendment of 10:05: over 5 GiB read in, over 1 GiB written out, under 2 GiB available."""
    read, written = v.get("host_memory", {}).get("paged_in_out_gib", [0, 0])
    return read > 5 or written > 1 or v["guard"]["available_min_gib"] < 2


BOUND = {"a": 0.97, "b": 1.02, "c": 1.02, "d": 1.02}
rule = {}
for s, bound in BOUND.items():
    arms = {
        m: [v for k, v in runs.items() if k.startswith(f"{s}-{m}")]
        for m in ("off", "on")
    }
    if not all(arms.values()):
        continue
    wall = {m: [v["report_seconds"]["wall"] for v in r] for m, r in arms.items()}
    # 9.5: b-on1 overlapped another job; a run that the host's paging makes invalid.
    out_of_rule = {k for k, v in runs.items() if invalid(v)} | {"b-on1"}
    every = wall
    wall = {
        m: [
            v["report_seconds"]["wall"]
            for k, v in runs.items()
            if k.startswith(f"{s}-{m}") and k not in out_of_rule
        ]
        for m in arms
    }
    if not all(wall.values()):
        continue
    ratio = median(wall["on"]) / median(wall["off"])
    spread = max((max(w) - min(w)) / min(w) for w in wall.values())
    rule[s] = {
        "wall": wall,
        "R": ratio,
        "every wall": every,
        "R with every run": median(every["on"]) / median(every["off"]),
        "left out": sorted(k for k in out_of_rule if k.startswith(s)),
        "bound": bound,
        "holds": ratio <= bound,
        "largest spread within an arm": spread,
        "undecided": spread > abs(ratio - bound),
        "same FITS within an arm": all(
            len({json.dumps(v["fits_sha256"]) for v in r}) == 1 for r in arms.values()
        ),
        "off FITS equal on": arms["off"][0]["fits_sha256"]
        == arms["on"][0]["fits_sha256"],
    }
    if s in "ab":
        for m, r in arms.items():
            want = archive[f"b3-6k-l20-{m}"]["fits_sha256"]
            rule[s][f"{m} FITS equal #71's"] = all(v["fits_sha256"] == want for v in r)
for name, v in runs.items():
    m, t = v["multiscale"], v["run_seconds"]
    part = {k: round(x, 1) for k, x in m["seconds"].items()}
    print(
        name,
        f"wall {v['report_seconds']['wall']:.1f} minor {t['minor']:.1f} resync {t['resync']:.1f}"
        f" major {t['major']:.1f} M {v['peak_memory_bytes'] / 2**30:.2f} E {v['estimate_gib']}"
        f" convolvers {m['convolvers_built']} twice {m['twice_convolved_psfs_built']}"
        f" avail {v['guard']['available_start_gib']}-{v['guard']['available_min_gib']}",
        part,
    )
print(json.dumps(rule, indent=1))
out.write_text(json.dumps({"rule": rule, "runs": runs}, indent=1) + "\n")
