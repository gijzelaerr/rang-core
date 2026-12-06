"""Collect the S3 replays of find-maxima-parallel into s3-runs.json: per run the
timings, the multiscale split, components, model sum and the SHA-256 of each
FITS; and per pair (same path, threads, cycles, rep) whether branch equals main."""

import hashlib
import json
import pathlib
import sys

runs = pathlib.Path(sys.argv[1])
out = {}
for d in sorted(p for p in runs.iterdir() if p.is_dir()):
    rep = d / "run-replay.json"
    if not rep.exists():
        continue
    r = json.loads(rep.read_text())
    fits = {
        f.name: hashlib.sha256(f.read_bytes()).hexdigest()
        for f in sorted(d.glob("*.fits"))
    }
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
    }
pairs = {}
for name, v in out.items():
    if name.startswith("branch-"):
        key = name[len("branch-") :]
        main = out.get("main-" + key)
        if main is None:
            continue
        same = (
            main["fits_sha256"] == v["fits_sha256"]
            and len(v["fits_sha256"]) == 8
            and main["components"] == v["components"]
            and main["model_sum"] == v["model_sum"]
            and main["convolutions"] == v["convolutions"]
            and main["convolvers_built"] == v["convolvers_built"]
        )
        pairs[key] = same
with open(sys.argv[2], "w") as f:
    json.dump({"runs": out, "identical": pairs}, f, indent=1)
print(f"{sum(pairs.values())}/{len(pairs)} pairs identical")
for k, same in pairs.items():
    if not same:
        print("DIFFERS", k)
