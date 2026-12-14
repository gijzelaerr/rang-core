"""Issue #463 table from run.py's runs.jsonl: per image side and thread count,
min-max over the repeats, in MB (1e6 bytes).

    python table.py runs.jsonl [--md]

Columns:
- model psf: the estimate's raw "psf 2n" phase (before the 1.03 margin);
- E: the estimate (largest phase x 1.03, plus the thread term above 8);
- peak: peak_memory_bytes (Windows peak working set), and the phase that set it;
- psf peak: the working set's peak during the 2n PSF pass. Measured (m) when
  the pass raised the high-water mark; otherwise reconstructed (r) as the
  working set at the pass's start plus the heap's rise within it
  (rss_bytes of the phase before + heap_peak - heap_end of the phase before),
  which agrees with the measured value within 1 MB where both exist
  (column recon err);
- overhead: psf peak - model psf (negative: the model is above the pass);
- nonheap: working set minus live heap at the PSF pass's start (code, thread
  stacks, allocator retention): the fixed overhead per thread count;
- E - peak: the bound's headroom.
Identical FITS: one SHA-256 set per side over every thread count and repeat.
"""

import json
import sys
from collections import defaultdict

MB = 1e6


def psf_peak(r):
    ph = r["memory_phases"]
    i = next(k for k, p in enumerate(ph) if p["label"] == "psf 2n")
    prev, cur = ph[i - 1], ph[i]
    recon = prev["rss_bytes"] + cur["heap_peak_bytes"] - prev["heap_end_bytes"]
    measured = cur["rss_peak_bytes"] > prev["rss_peak_bytes"]
    nonheap = prev["rss_bytes"] - prev["heap_end_bytes"]
    return (cur["rss_peak_bytes"] if measured else recon), measured, recon, nonheap


def setter(r):
    peak = r["peak_memory_bytes"]
    for p in r["memory_phases"]:
        if p["rss_peak_bytes"] == peak:
            return p["label"]
    return "?"


def rng(v, f="{:.1f}"):
    lo, hi = min(v), max(v)
    return f.format(lo) if f.format(lo) == f.format(hi) else f"{f.format(lo)}-{f.format(hi)}"


def main():
    rows = [json.loads(line) for line in open(sys.argv[1], encoding="utf-8")]
    md = "--md" in sys.argv
    cells = defaultdict(list)
    hashes = defaultdict(set)
    for r in rows:
        if r["rc"] != 0:
            print("FAILED", r["side"], r["threads"], r["rep"], r.get("log", "")[-300:])
            continue
        cells[(r["side"], r["threads"])].append(r)
        hashes[r["side"]].add(json.dumps(r["fits"], sort_keys=True))
    head = [
        "side", "j", "runs", "model psf", "E", "peak", "peak set by", "psf peak",
        "overhead", "recon err", "nonheap", "E - peak",
    ]  # fmt: skip
    print(("| " + " | ".join(head) + " |") if md else "\t".join(head))
    if md:
        print("| " + " | ".join("---:" if h not in ("peak set by",) else "---" for h in head) + " |")
    for (side, j), rs in sorted(cells.items()):
        mp = [r["model"]["psf 2n"] / MB for r in rs]
        e = [r["estimate_bytes"] / MB for r in rs]
        pk = [r["peak_memory_bytes"] / MB for r in rs]
        pp = [psf_peak(r) for r in rs]
        kinds = "m" if all(p[1] for p in pp) else ("r" if not any(p[1] for p in pp) else "m/r")
        ov = [p[0] / MB - m for p, m in zip(pp, mp)]
        err = [(p[0] - p[2]) / MB for p in pp if p[1]]
        nh = [p[3] / MB for p in pp]
        hd = [a - b for a, b in zip(e, pk)]
        set_by = sorted({setter(r) for r in rs})
        cols = [
            str(side), str(j), str(len(rs)), rng(mp), rng(e), rng(pk), ", ".join(set_by),
            f"{rng([p[0] / MB for p in pp])} ({kinds})", rng(ov, "{:+.1f}"),
            rng(err, "{:+.2f}") if err else "-", rng(nh), rng(hd, "{:+.1f}"),
        ]  # fmt: skip
        print(("| " + " | ".join(cols) + " |") if md else "\t".join(cols))
    for side, h in sorted(hashes.items()):
        print(f"side {side}: {len(h)} distinct FITS hash set(s) over every thread count and repeat")


if __name__ == "__main__":
    main()
