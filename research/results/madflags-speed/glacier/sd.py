"""Restore the after-image copy at its own path, run the Sd selfcal round, print its wall seconds and the selfcal-sd hash differences."""

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, sys.argv[1] + "/tools")
import output_hash_gate as g

work = Path(sys.argv[2])
tag = sys.argv[3]
prefix = sys.argv[4:]  # ["cprofile"]: run under cProfile
run = work
ms = run / "a1-small.ms"
for n in ("a1-small.ms", "a1-small.ms.rang-run"):
    if (run / n).exists():
        shutil.rmtree(run / n)
    shutil.copytree(work / "snap" / n, run / n)
cp = (
    ["-m", "cProfile", "-o", str(work.parent / f"prof-{tag}.out")]
    if prefix == ["cprofile"]
    else []
)
cmd = (
    [sys.executable]
    + cp
    + ["-m", "rang.core_cli", "selfcal", str(run / "config-sd.yaml"), str(ms)]
)
t = time.perf_counter()
with open(run / f"sd-{tag}.log", "w") as out:
    rc = subprocess.call(
        cmd, stdout=out, stderr=subprocess.STDOUT, env=g.stage_env(g.THREADS)
    )
wall = time.perf_counter() - t
items = {
    n: g.digest(v)
    for n, v in g.stage_items(g.SD_CASE, ms, ms.with_name(ms.name + ".rang-run"))
}
ref = json.loads(g.REFERENCE.read_text())
want = g.find_entry(ref, g.platform_key(), g.runtime_key())[1]["hashes"][g.SD_CASE]
print(
    json.dumps(
        {
            "tag": tag,
            "rc": rc,
            "wall": round(wall, 2),
            "flag": items.get("ms:FLAG", "")[:16],
            "diff": g.compare({g.SD_CASE: items}, {g.SD_CASE: want})
            if want
            else "noref",
        }
    )
)
