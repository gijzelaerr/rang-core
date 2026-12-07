# SPDX-License-Identifier: MIT
"""Collect the S3 replays of s3-f32.sh into s3-f32-runs.json: per run the
timings, the multiscale split, components, model sum and the SHA-256 of each
FITS (from the run's fits.sha256; the FITS are deleted after hashing); per
pair (same resync, precision, threads, cycles, tag) whether branch equals
main; and the checks that the options change the bytes at all."""

import hashlib
import json
import pathlib
import sys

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
        "wall_seconds": r["wall_seconds"],
        "split": m["seconds"],
        "convolutions": m["convolutions"],
        "convolvers_built": m["convolvers_built"],
        "sub_minor_loops": m["sub_minor_loops"],
        "fits_sha256": fits,
        # One digest for the eight FITS: of their digests in file-name order.
        "fits_set": hashlib.sha256(
            "".join(fits[k] for k in sorted(fits)).encode()
        ).hexdigest(),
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
            and main["convolutions"] == v["convolutions"]
            and main["convolvers_built"] == v["convolvers_built"]
        )
# The options are not no-ops: on main, f32 differs from f64 and the two resyncs
# differ, for the same threads, cycles and tag.
distinct = {}
for name, v in out.items():
    if not name.startswith("main-"):
        continue
    for a, b, label in (
        ("-f32-", "-f64-", "precision"),
        ("main-def-", "main-nofou-", "resync"),
    ):
        other = out.get(name.replace(a, b)) if a in name else None
        if other is not None:
            distinct[f"{label}: {name}"] = v["fits_sha256"] != other["fits_sha256"]
with open(sys.argv[2], "w") as f:
    json.dump(
        {"runs": out, "identical": pairs, "options_change_bytes": distinct}, f, indent=1
    )
print(f"{sum(pairs.values())}/{len(pairs)} pairs identical")
print(f"{sum(distinct.values())}/{len(distinct)} option checks differ")
for k, same in pairs.items():
    if not same:
        print("DIFFERS", k)
for k, differ in distinct.items():
    if not differ:
        print("SAME BYTES", k)
