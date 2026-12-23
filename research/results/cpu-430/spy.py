# SPDX-License-Identifier: MIT
"""cpu-430: summarise a py-spy speedscope file (research/cpu-attribution-430.md section 5).

    python3 spy.py FILE.speedscope.json [--pid PID] [--window A B] [--top N] [--match TEXT]

For every sampled thread (or those of PID): samples, the top leaf frames and the top
inclusive frames (a frame counted once per sample). --window keeps samples whose position
in the thread's sample list falls in [A, B) seconds at py-spy's rate (20 Hz unless --rate).
--match keeps samples whose stack contains TEXT. Standard library only.
"""

import argparse
import json
from collections import Counter


def frame_name(f):
    n = f.get("name", "?")
    file = f.get("file", "")
    short = file.rsplit("/", 1)[-1]
    return f"{n} ({short}:{f.get('line', '')})" if short else n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--pid")
    ap.add_argument("--top", type=int, default=15)
    ap.add_argument("--rate", type=float, default=20.0)
    ap.add_argument("--window", nargs=2, type=float)
    ap.add_argument("--match")
    ap.add_argument(
        "--buckets",
        help="NAME=TEXT[|TEXT],...: each sample to the first bucket whose TEXT is in a frame",
    )
    a = ap.parse_args()
    with open(a.file) as f:
        d = json.load(f)
    frames = [frame_name(f) for f in d["shared"]["frames"]]
    for prof in d["profiles"]:
        name = prof.get("name", "")
        if a.pid and f"pid {a.pid}" not in name and a.pid not in name:
            continue
        samples = prof["samples"]
        if a.window:
            lo, hi = int(a.window[0] * a.rate), int(a.window[1] * a.rate)
            samples = samples[lo:hi]
        if a.match:
            samples = [s for s in samples if any(a.match in frames[i] for i in s)]
        if not samples:
            continue
        leaf, incl = Counter(), Counter()
        for s in samples:
            if s:
                leaf[frames[s[-1]]] += 1
            for i in set(s):
                incl[frames[i]] += 1
        n = len(samples)
        print(f"== {name}: {n} samples ({n / a.rate:.1f} s at {a.rate:g} Hz)")
        if a.buckets:
            spec = [b.split("=", 1) for b in a.buckets.split(",")]
            got = Counter()
            for smp in samples:
                names = [frames[i] for i in smp]
                for b, texts in spec:
                    if any(t in f for t in texts.split("|") for f in names):
                        got[b] += 1
                        break
                else:
                    got["(rest)"] += 1
            for b, c in got.most_common():
                print(f"    bucket {b:28s} {100 * c / n:5.1f} %  {c / a.rate:7.1f} s")
        print("  leaf:")
        for f, c in leaf.most_common(a.top):
            print(f"    {100 * c / n:5.1f} %  {f[:150]}")
        print("  inclusive:")
        for f, c in incl.most_common(a.top):
            print(f"    {100 * c / n:5.1f} %  {f[:150]}")


if __name__ == "__main__":
    main()
