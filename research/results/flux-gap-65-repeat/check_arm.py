# SPDX-License-Identifier: MIT
"""flux-gap-65-repeat arm validity V (research/flux-gap-65-repeat.md section 4).

    python check_arm.py RUN_DIR OUT.json

RUN_DIR is arm R+'s rang run directory (`out/run`). (a) Every GeMClean argv
(`image-report.json` of round 1, round 2 and the final image) carries
`-padding 1.3`; (b) `selfcal/summary.json` records `solver_flags` with
`mode: quartical` in both rounds. Exit 1 when V fails.
"""

import json
import sys
from pathlib import Path

run, out = Path(sys.argv[1]), Path(sys.argv[2])
res = {"argv": {}, "solver_flags": []}
reports = sorted(run.glob("selfcal/*/*/image-report.json"))
for rep in reports:
    argv = json.loads(rep.read_text())["argv"]
    ok = any(
        a == "-padding" and float(argv[i + 1]) == 1.3 for i, a in enumerate(argv[:-1])
    )
    res["argv"][str(rep.relative_to(run))] = ok
summ = json.loads((run / "selfcal" / "summary.json").read_text())
for fld in summ["fields"]:
    for rnd in fld["rounds"]:
        sf = rnd.get("solve", {}).get("settings", {}).get("solver_flags") or {}
        res["solver_flags"].append({"mode": sf.get("mode"), "added": sf.get("added"),
                                    "seconds": sf.get("seconds")})  # fmt: skip
res["V_padding"] = len(reports) == 3 and all(res["argv"].values())
res["V_solver_flags"] = len(res["solver_flags"]) == 2 and all(
    s["mode"] == "quartical" for s in res["solver_flags"]
)
res["V"] = res["V_padding"] and res["V_solver_flags"]
out.write_text(json.dumps(res, indent=1))
print(json.dumps(res))
sys.exit(0 if res["V"] else 1)
