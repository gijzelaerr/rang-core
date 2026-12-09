# SPDX-License-Identifier: MIT
"""Collect the S3 replays of s3.sh into s3-runs.json: per run the timings, the
multiscale split, components, model sum and the SHA-256 of each FITS (from the
run's fits.sha256; the FITS are deleted after hashing); per pair (same resync,
precision, tag, repetition) whether the branch equals main: the FITS bytes and
the multiscale report without its times (per-scale components, convolutions,
convolvers and twice-convolved PSFs built, sub-minor loops)."""

import json
import pathlib
import sys


def untimed(v):
    """The report without wall times (keys naming seconds)."""
    if isinstance(v, dict):
        return {
            k: untimed(x)
            for k, x in v.items()
            if "second" not in k and k not in ("seconds", "timings")
        }
    if isinstance(v, list):
        return [untimed(x) for x in v]
    return v


runs = pathlib.Path(sys.argv[1])
out = {}
for d in sorted(p for p in runs.iterdir() if p.is_dir()):
    rep = d / "run-replay.json"
    sha = d / "fits.sha256"
    if not rep.exists() or not sha.exists():
        print("INCOMPLETE", d.name)
        continue
    r = json.loads(rep.read_text())
    fits = {}
    for line in sha.read_text().splitlines():
        digest, name = line.split(maxsplit=1)
        fits[name.lstrip("*")] = digest
    m = r["multiscale"]
    out[d.name] = {
        "components": r["components"],
        "cycles": r["cycles"],
        "model_sum": r["model_sum"],
        "timings": r["timings"],
        "clean_seconds": r["clean_seconds"],
        "split": m["seconds"],
        "report_untimed": untimed(m),
        "fits_sha256": fits,
    }
pairs = {}
for name, v in out.items():
    if name.startswith("branch-"):
        key = name[len("branch-") :]
        main = out.get("main-" + key)
        if main is None:
            continue
        pairs[key] = (
            main["fits_sha256"] == v["fits_sha256"]
            and len(v["fits_sha256"]) == 8
            and main["components"] == v["components"]
            and main["model_sum"] == v["model_sum"]
            and main["report_untimed"] == v["report_untimed"]
        )
with open(sys.argv[2], "w") as f:
    json.dump({"runs": out, "identical": pairs}, f, indent=1)
print(f"{sum(pairs.values())}/{len(pairs)} pairs identical")
for k, same in pairs.items():
    if not same:
        print("DIFFERS", k)
print("run: components, clean s, find_maxima s")
for name, v in out.items():
    print(name, v["components"], round(v["clean_seconds"], 2), round(v["split"].get("find_maxima", -1), 2))
