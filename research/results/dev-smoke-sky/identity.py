# SPDX-License-Identifier: MIT
"""Section 10.1 and 10.2: identity.py SCRATCH OUT.json (dev_bench_main.py is
`git show 1f40b588:tools/dev_bench.py`)"""

import importlib.util
import json
import sys
from pathlib import Path

S, root = Path(sys.argv[1]), Path(__file__).resolve().parents[3]


def mod(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


old, new = mod(S / "dev_bench_main.py", "old"), mod(root / "tools/dev_bench.py", "new")
o = S / "cfgcmp"
o.mkdir(exist_ok=True)
res = {"config_byte_identical_main_branch": {}}
for n in old.CONFIGS:
    a = old.configure(n, S / "Dcfg", o)[0].read_bytes()
    b = new.configure(n, S / "Dcfg", o)[0].read_bytes()
    res["config_byte_identical_main_branch"][n] = a == b
new.configure("dev-smoke-sky", S / "Dcfg", o)
res["sky_strategy_equals_staticall"] = (
    o / "dev-smoke-sky-strategy.yaml"
).read_bytes() == (
    root / "research/results/gsec-scan3/firstpass_UHF_staticall.yaml"
).read_bytes()
s = json.loads((S / "sky/run/selfcal/summary.json").read_text())
res["sky_selfcal_solve"] = s["fields"][0]["rounds"][0]["solve"]
for k in ("smoke", "smoke-main"):
    d = json.loads((S / k / "bench.json").read_text())
    res[f"{k}_differences_from"] = [d["expect"], d["differences"]]
Path(sys.argv[2]).write_text(json.dumps(res, indent=1) + "\n")
print(json.dumps(res)[:900])
