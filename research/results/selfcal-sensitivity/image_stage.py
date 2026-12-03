# SPDX-License-Identifier: MIT
"""The image stage's input again from a kept dev-smoke run, for
research/selfcal-sensitivity.md: image_stage.py BENCH_OUT WORK_DIR.

Copies the MS and its flag versions, restores the flags the selfcal stage saved
before it wrote, and writes `argv.json` for arms.py: the round-1 image command
on CORRECTED_1GC (the image stage's CORRECTED_DATA)."""

import json
import shutil
import sys
from pathlib import Path

from rang import core_writeback

bench, work = Path(sys.argv[1]), Path(sys.argv[2])
work.mkdir(parents=True)
src = next(bench.glob("*.ms"))
ms = work / src.name
shutil.copytree(src, ms)
fv = Path(f"{src}.flagversions")
shutil.copytree(fv, f"{ms}.flagversions")
name = next(p.name[6:] for p in fv.iterdir() if p.name.startswith("flags.rang_selfcal"))
core_writeback.restore_flags(ms, name)
s = json.loads((bench / "run" / "selfcal" / "summary.json").read_text())
argv = s["fields"][0]["rounds"][0]["image"]["argv"]
argv = argv[argv.index("-name") :]
argv[argv.index("-data-column") + 1] = "CORRECTED_1GC"
(work / "argv.json").write_text(json.dumps(argv) + "\n")
print(name, argv)
