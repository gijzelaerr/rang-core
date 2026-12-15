# SPDX-License-Identifier: MIT
"""Issue #532 section 12.3: heap growth with the thread count on the simulated
MS of `gemclean_sim write` (cloud container, 4 cores, main 404cae3f's gemclean,
-weight briggs 0.5 -wgridder-accuracy 1e-6 -memory-report). Reports in
../threads/<tag>-report.json: s = 1024² (2″), j = 2048² (1″), L = 4096² (0.5″),
then the thread count. Prints, per side, the largest per-phase growth of the
binary's heap peak and of peak_memory_bytes between thread counts.

    python research/results/gemclean-mem-532/scripts/threads532.py
"""

import itertools
import json
from pathlib import Path

D = Path(__file__).resolve().parents[1] / "threads"
MIB = 2**20
SETS = {
    "1024²": ("s", (1, 16)),
    "2048²": ("j", (1, 4, 8, 16)),
    "4096²": ("L", (1, 8, 16)),
}


def main():
    print(
        "| side | threads | largest heap growth (phase) | MiB | per added thread | peak_memory growth (MiB) |"
    )
    print("| --- | --- | --- | ---: | ---: | ---: |")
    for side, (p, js) in SETS.items():
        rep = {j: json.loads((D / f"{p}{j}-report.json").read_text()) for j in js}
        for a, b in itertools.pairwise(js):
            pa, pb = rep[a]["memory"]["phases"], rep[b]["memory"]["phases"]
            d = {
                x["label"]: (y["heap_peak_bytes"] - x["heap_peak_bytes"]) / MIB
                for x, y in zip(pa, pb, strict=True)
            }
            lab, v = max(d.items(), key=lambda kv: kv[1])
            dm = (rep[b]["peak_memory_bytes"] - rep[a]["peak_memory_bytes"]) / MIB
            print(
                f"| {side} | {a} -> {b} | {lab} | {v:.1f} | {v / (b - a):.2f} | {dm:.1f} |"
            )


if __name__ == "__main__":
    main()
