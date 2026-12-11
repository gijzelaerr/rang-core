"""Build the gate's after-image snapshot once: work/snap/{a1-small.ms, .rang-run}, config-sd.yaml."""

import shutil
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1] + "/tools")
import output_hash_gate as g

work = Path(sys.argv[2])
work.mkdir(parents=True, exist_ok=True)
ms = g.generate(work)
cfg = g.write_config(work)
for st in g.STAGES[1:5]:
    g.run_stage(st, cfg, ms, g.THREADS)
snap = work / "snap"
shutil.copytree(ms, snap / ms.name)
rd = ms.with_name(ms.name + ".rang-run")
shutil.copytree(rd, snap / rd.name)
g.write_config(work, selfcal=g.SELFCAL_SD, name="config-sd.yaml")
print("ok", g.STAGES[1:5])
