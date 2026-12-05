# SPDX-License-Identifier: MIT
"""The default-accuracy record of research/agent-benchmark.md section 8: the
reference of AB-05 and AB-06 without -wgridder-accuracy, seeds 0 to 9.

    python research/results/agent-benchmark/default_accuracy.py WORKDIR
"""

import importlib.util
import json
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location("bench", "tools/agent_bench.py")
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)
work = Path(sys.argv[1])
out = {}
for task, opts, name, key in (
    (
        "AB-05",
        ["-predict", "-size", "64", "64", "-scale", "2asec", "-field", "0", "-j", "1"],
        "sky",
        "XX and YY against the direct Fourier sum (relative L2)",
    ),
    (
        "AB-06",
        [
            "-size",
            "128",
            "128",
            "-scale",
            "4asec",
            "-niter",
            "0",
            "-weight",
            "natural",
            "-data-column",
            "DATA",
            "-field",
            "0",
            "-no-update-model-required",
            "-j",
            "1",
        ],
        "img",
        "dirty peak against the planted flux (relative)",
    ),
):
    vals = []
    for seed in range(10):
        run = b.prepare(task, seed, work)
        ws = run / "workspace"
        call, _ = b.direct_caller(ws, True)
        b._confirmed(
            call, "gemclean", ms=str(ws / "obs.ms"), name=str(ws / name), options=opts
        )
        r = b.score_run(run)
        vals.append(next(c["value"] for c in r["checks"] if c["check"] == key))
    out[task] = {
        "min": min(vals),
        "max": max(vals),
        "passes_1e-5": sum(v <= 1e-5 for v in vals),
    }
print(json.dumps(out, indent=1))
